import json, pathlib, subprocess, sys
import pandas as pd
import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "tests"))

from extrator import ouvidoria as ouv  # noqa: E402
from extrator.common import norm  # noqa: E402
from gerar_fixture import gerar  # noqa: E402


@pytest.fixture(scope="session")
def saida(tmp_path_factory):
    ent = gerar(tmp_path_factory.mktemp("entrada"))
    out = tmp_path_factory.mktemp("saida")
    r = subprocess.run([sys.executable, "-m", "extrator", "--entrada", str(ent), "--saida", str(out)],
                       cwd=RAIZ / "src", capture_output=True, text=True)
    assert r.returncode == 0, r.stderr + r.stdout
    return out


def test_so_gera_json_e_nenhum_html(saida):
    nomes = sorted(p.name for p in saida.iterdir())
    assert nomes == ["lai.json", "meta.json", "ouvidoria.json", "painel.json"]


def test_painel_json_tem_tudo_que_o_html_precisa(saida):
    j = json.loads((saida / "painel.json").read_text(encoding="utf8"))
    assert {"versao", "gerado_em", "ano", "ouvidoria", "lai", "lai_anos", "textos", "meta"} <= set(j)
    assert j["ouvidoria"] == json.loads((saida / "ouvidoria.json").read_text(encoding="utf8"))
    assert j["lai_anos"][-1] == str(j["ano"]) and "{{" not in json.dumps(j)
    for k in ("TOTAL", "D_RES", "D_LAI", "ANO_FIM", "GERADO_EM", "PRAZO_NOTA", "SAT_MEDIA"):
        assert j["textos"][k]


def test_json_tem_o_mesmo_esquema_da_baseline(saida):
    base = json.loads((RAIZ / "baseline" / "ouvidoria.json").read_text(encoding="utf8"))
    novo = json.loads((saida / "ouvidoria.json").read_text(encoding="utf8"))
    assert set(novo) == set(base)
    assert set(novo["pf"]) == set(base["pf"])
    assert novo["tipos"][0]["v"] >= novo["tipos"][-1]["v"]
    assert sum(s["v"] for s in novo["situacao"]) == novo["total"]
    lai_b = json.loads((RAIZ / "baseline" / "lai.json").read_text(encoding="utf8"))
    lai_n = json.loads((saida / "lai.json").read_text(encoding="utf8"))
    assert "Todo o período" in lai_n
    for ano, bloco in lai_n.items():
        assert set(bloco) == set(lai_b["2026"]), ano


def test_so_o_orgao_configurado(saida):
    meta = json.loads((saida / "meta.json").read_text(encoding="utf8"))
    assert meta["linhas"]["ouvidoria"] == 500      # 100 das 600 são de outro órgão na fixture
    assert meta["linhas"]["pedidos"] == 320


def test_formula_satisfacao_reproduz_o_painel():
    # 70 respostas com a distribuição do painel (42,86/22,86/11,43/8,57/14,29) => 67,86%
    n = {"Muito satisfeito": 30, "Satisfeito": 16, "Regular": 8, "Insatisfeito": 6, "Muito insatisfeito": 10}
    s = pd.Series([k for k, v in n.items() for _ in range(v)])
    notas = ouv._nota_satisfacao(s)
    assert round((notas.mean() - 1) / 4 * 100, 2) == 67.86


def test_norm():
    assert norm("Raça/Cor") == "raca_cor"
    assert norm("Código Órgão Siorg") == "codigo_orgao_siorg"
