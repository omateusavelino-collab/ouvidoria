"""Testes do caminho Power BI: decodificador (respostas reais), montagem da consulta e mapeamento (painel falso)."""
import json, pathlib, subprocess, sys
import pandas as pd
import pytest
import yaml

RAIZ = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))
sys.path.insert(0, str(RAIZ / "tests"))

from extrator import pbi_lai, pbi_resolveu  # noqa: E402
from extrator.dsr import decodificar  # noqa: E402
from extrator.powerbi import Consulta, lit, quadro, vazio  # noqa: E402

REAIS = json.loads((RAIZ / "tests" / "fixtures" / "dsr_reais.json").read_text(encoding="utf8"))
CFG = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf8"))
BASE_O = json.loads((RAIZ / "data" / "baseline_ouvidoria.json").read_text(encoding="utf8"))
BASE_L = json.loads((RAIZ / "data" / "baseline_lai.json").read_text(encoding="utf8"))


# ---------------------------------------------------------------- decodificador (HAR reais)
def test_dsr_medida_unica_na_chave():
    _, l = decodificar(REAIS["res_qtd"])
    assert l == [[6873285]]


def test_dsr_tabela_com_colunas_e_medidas():
    nomes, l = decodificar(REAIS["res_faixa"])
    assert nomes[0] == "DimPessoa.DescFaixaEtaria" and l[0][:2] == ["0-19 anos", 3070]


def test_dsr_mascaras_repeticao_e_nulo():
    _, l = decodificar(REAIS["lai_recurso"])
    assert l[0][0] == "Pedidos decididos na resposta inicial" and l[0][1] == 1576179 and l[1][2] == 1719011  # R repete o total


def test_dsr_data():
    _, l = decodificar(REAIS["lai_ref"])
    assert l[0][1].year == 2026


# ---------------------------------------------------------------- construtor de consulta
def test_literais():
    assert lit("a'b")["Literal"]["Value"] == "'a''b'"
    assert lit(3)["Literal"]["Value"] == "3L"
    assert lit(pd.Timestamp(2026, 1, 1))["Literal"]["Value"] == "datetime'2026-01-01T00:00:00'"


def test_consulta_igual_ao_formato_do_painel():
    c = Consulta(["FatManifestacao::Qtd Manifestações", "Calendario.Ano"],
                 [("in", "Ouvidoria.Esfera", ["Federal"]), ("ge", "Calendario.Data", pd.Timestamp(2026, 1, 1))]).comando()
    q = c["SemanticQueryDataShapeCommand"]["Query"]
    assert {f["Entity"] for f in q["From"]} == {"FatManifestacao", "Calendario", "Ouvidoria"}
    assert "Measure" in q["Select"][0] and "Column" in q["Select"][1]
    assert q["Where"][0]["Condition"]["In"]["Values"] == [[{"Literal": {"Value": "'Federal'"}}]]
    assert q["Where"][1]["Condition"]["Comparison"]["ComparisonKind"] == 2        # >= (igual ao painel)
    assert c["SemanticQueryDataShapeCommand"]["Binding"]["Primary"]["Groupings"][0]["Projections"] == [0, 1]


def test_agregacao_e_filtro_de_periodo_lai():
    c = Consulta(["min:0010_dim_manifestacao.DatRegistro"],
                 [("in", "__filtro_data.Parâmetro_do_slicer Campos", ["'0150_slicer_periodos_especial'[DatRegistro]"])]).comando()
    q = c["SemanticQueryDataShapeCommand"]["Query"]
    assert q["Select"][0]["Aggregation"]["Function"] == 3
    # o painel envia as aspas duplicadas dentro do literal
    assert q["Where"][0]["Condition"]["In"]["Values"][0][0]["Literal"]["Value"] == "'''0150_slicer_periodos_especial''[DatRegistro]'"


# ---------------------------------------------------------------- mapeamento com painel falso
MCOM = "MCOM - Ministério das Comunicações"


class PainelFalso:
    """Responde às consultas com tabelas prontas, como o Power BI responderia para o MCom."""

    def __init__(self, respostas: dict):
        self.r, self.chamadas = respostas, []

    def consultar(self, sel, filtros=None, limite=0):
        self.chamadas.append((tuple(sel), filtros))
        chave = tuple(sel)
        if chave not in self.r:
            raise RuntimeError(f"Consulta inesperada {sel}")
        v = self.r[chave]
        v = v(filtros) if callable(v) else v
        return quadro(v, list(sel))


FM = "FatManifestacao::"


def respostas_resolveu():
    S = "FatRespostaPesquisaSatisfacao.R_Você está satisfeito com o atendimento prestado?"
    r = {
        ("Ouvidoria.NomeOuvidoria",): [["Outro órgão"], [MCOM]],
        ("max:FatManifestacao.DatRegistro",): [[pd.Timestamp(2026, 11, 10)]],
        (FM + "Qtd Manifestações",): [[912]],
        (FM + "Qtd Manifestações Respondidas",): [[687]], (FM + "Qtd Manifestações Arquivadas",): [[151]],
        (FM + "Qtd Manifestações em Tratamento",): [[74]],
        ("FatRencaminhamento::Qtd Reencaminhamentos",): [[522]],
        (FM + "% Respondidas Dentro do Prazo",): [[1.0]], (FM + "% Respondidas Fora do Prazo",): [[0.0]],
        (FM + "% Em Tratamento Dentro do Prazo",): [[0.9]], (FM + "% Em Tratamento Fora do Prazo",): [[0.1]],
        ("Calendario.MesNum", FM + "Qtd Manifestações"): [[m, 100 + m] for m in range(1, 12)],
        ("Calendario.Ano", FM + "Tempo Médio (dias)", FM + "%Resolutividade Ouvidoria SIM"):
            [[2025, 17.04, 0.999], [2026, 17.5, 1.0]],
        ("DimManifestação.DescTipoManifestacao", FM + "Qtd Manifestações"):
            [["Solicitação", 379], ["Denúncia", 329], ["Reclamação", 131], ["Elogio", 37], ["Sugestão", 36]],
        ("DimAssunto.DescAssunto", FM + "Qtd Manifestações"): [["TV, Radiodifusão e outras mídias", 439], [None, 10]],
        ("DimSubAssunto.DescSubAssunto", FM + "Qtd Manifestações"): [["Canais de TV", 59], ["Aposentadorias e Pensões", 61]],
        (S, "countnonnull:FatRespostaPesquisaSatisfacao.IdManifestacao"):
            [["😀 Muito Satisfeito", 30], ["🙂 Satisfeito", 16], ["😐 Regular", 8], ["🙁 Insatisfeito", 6], ["😠 Muito Insatisfeito", 10]],
        (FM + "%Satisfacao",): [[0.6786]], (FM + "QtdRespostaPesquisa",): [[70]],
        (FM + "Qtd Pessoa Física",): [[475]],
        ("DimPessoa.DescFaixaEtaria", FM + "Qtd Pessoa Faixa Etária Informada"):
            [["0-19 anos", 1], ["20-39 anos", 26], ["40-59 anos", 48], ["60-79 anos", 14], ["80+ anos", 3], ["Não informado", 9]],
        ("DimPessoa.DescGenero", FM + "Qtd Pessoa Gênero Informado"): [["Masculino", 70], ["Feminino", 22], ["Outro", 1]],
        ("DimPessoa.SigUF", FM + "Qtd Pessoa Física UF Informada"): [["SP", 17], ["DF", 8], ["Não informado", 3]],
        ("DimPessoa.DescRacaCor", FM + "Qtd Pessoa Raça/Cor Informada"): [["Branca", 45], ["Parda", 25]],
        ("DimPessoa.DescEscolaridade", FM + "Qtd Pessoa Escolaridade Informada"): [["Ensino Médio", 18]],
        ("DimPessoa.DescProfissao", FM + "Qtd Pessoa Profissão Informada"): [["Professor", 7]],
        ("DimPessoa.DescTipoInstituicao", FM + "Qtd Pessoa Tipo Instituição Informada"): [["Veículo de comunicação", 1]],
        ("DimPessoa.SigUF", FM + "Qtd Pessoa Jurídica UF Informada"): [["MG", 1]],
    }
    return r


def test_resolveu_mapeia_para_o_formato_do_html():
    p = PainelFalso(respostas_resolveu())
    d, tk, avisos, est = pbi_resolveu.extrair(p, CFG, BASE_O, hoje=pd.Timestamp(2026, 12, 7))
    assert d["total"] == 912 and [s["v"] for s in d["situacao"]] == [687, 151, 74]
    assert d["mensal"]["meses"][-1] == "Nov*" and len(d["mensal"]["v"]) == 11     # 10/11 = mês parcial
    assert d["anos"] == ["2020", "2021", "2022", "2023", "2024", "2025", "2026"] and d["tempo"][-1] == 17.5 and d["resol"][-1] == 100.0
    assert d["tipos"][0]["l"] == "Solicitação" and d["tipos"][-1]["l"] == "Simplifique" and d["tipos"][-1]["v"] == 0
    assert d["assuntos"][1] == ["Não informado", 10]
    assert d["satisfacao"]["media"] == 67.86 and d["satisfacao"]["respostas"] == 70 and d["satisfacao"]["niveis"][0]["p"] == 42.86
    assert d["pf"]["idade"]["d"][-1] == ["80 anos ou mais", 3] and d["pf"]["idade"]["n"] == 92
    assert d["pf"]["uf"] == {"n": 25, "d": {"SP": 17, "DF": 8}}
    assert set(d) == set(BASE_O) and set(d["pf"]) == set(BASE_O["pf"])
    assert tk["TOTAL"] == "912" and tk["ENCAM"] == "522" and tk["PRAZO_TRAT_PCT"] == "90" and tk["D_RES"] == "10/11/2026"
    assert est == [] and avisos == []
    # filtros: órgão, página e "ano corrente" chegaram em todas as consultas do ano
    filtros = dict(p.chamadas)[(FM + "Qtd Manifestações",)]
    assert ("in", "Ouvidoria.NomeOuvidoria", [MCOM]) in filtros and ("ge", "Calendario.Data", pd.Timestamp(2026, 1, 1)) in filtros


def test_um_bloco_que_falha_nao_derruba_o_painel():
    r = respostas_resolveu()
    del r[("DimPessoa.DescGenero", FM + "Qtd Pessoa Gênero Informado")]
    d, tk, avisos, est = pbi_resolveu.extrair(PainelFalso(r), CFG, BASE_O, hoje=pd.Timestamp(2026, 12, 7))
    assert d["pf"]["genero"] == BASE_O["pf"]["genero"] and est == ["pf.genero"] and "gênero" in avisos[0]


M, CAL, MAN, REC, ORG = "Medidas::", "0001_dim_calendario", "0010_dim_manifestacao", "0030_dim_recursos", "0050_dim_ouvidoria"


def respostas_lai():
    A = f"{CAL}.NumAno"
    r = {
        (f"{ORG}.NomOuvidoria",): [["MEC"], [MCOM]],
        ("max:0003_data_da_carga_e_de_referencia.DatReferencia",): [[pd.Timestamp(2026, 12, 6)]],
        (f"min:{MAN}.DatRegistro",): [[pd.Timestamp(2012, 5, 15)]],
    }
    for medida, v26, v21, todo in (("pedidos_qtd", 912, 501, 3500), ("pedidos_qtd_respondidos", 900, 501, 3400),
                                   ("pedidos_tempo_medio_resposta", 17.5, 15.5, 15.0), ("solicitantes_qtd", 74, 319, 1200),
                                   ("avaliacoes_media", 4.0, 4.23, 4.1), ("avaliacoes_qtd", 10, 26, 100),
                                   ("pedidos_qtd_no_prazo", 100, 200, 900), ("pedidos_qtd_fora_prazo", 0, 0, 0)):
        r[(A, M + medida)] = [[2021, v21], [2026, v26]]
        r[(M + medida,)] = [[todo]]
    r[(A, f"{MAN}.DescTemRecurso", M + "pedidos_qtd")] = [[2021, "Pedidos que chegaram a recurso", 72], [2021, "Pedidos decididos na resposta inicial", 429]]
    r[(f"{MAN}.DescTemRecurso", M + "pedidos_qtd")] = [["Pedidos que chegaram a recurso", 142], ["Pedidos decididos na resposta inicial", 3358]]
    for chave, dim, medida, linhas in (
            ("dec", f"{MAN}.DescAvaliacaoManifestacao", "pedidos_qtd_respondidos", [["Acesso Concedido", 80], ["Acesso Negado", 20]]),
            ("ass", f"{MAN}.DescAssunto", "pedidos_qtd_com_assunto", [["Telecomunicações", 3], ["Transparência", 1]]),
            ("recdec", f"{REC}.DescTipoRespostaRecurso", "recursos_qtd_respondidos", [["Indeferido", 30], ["Deferido", 70]])):
        r[(A, dim, M + medida)] = [[2021, k, v] for k, v in linhas]
        r[(dim, M + medida)] = linhas
    cats = [["1ª Instância", "Mantém decisão", 50], ["1ª Instância", "Reverte decisão", 40], ["1ª Instância", "Reverte parcialmente", 10]]
    r[(A, f"{REC}.DescInstanciaRecurso", f"{REC}.DescCategoriaDecisao", M + "pedidos_qtd_com_recursos_respondidos")] = [[2021, *c] for c in cats]
    r[(f"{REC}.DescInstanciaRecurso", f"{REC}.DescCategoriaDecisao", M + "pedidos_qtd_com_recursos_respondidos")] = cats
    return r


def test_lai_mapeia_para_o_formato_do_html():
    d, tk, avisos, est = pbi_lai.extrair(PainelFalso(respostas_lai()), CFG, BASE_L, hoje=pd.Timestamp(2026, 12, 7))
    assert list(d) == ["2020", "2021", "2022", "2023", "2024", "2025", "2026", "Todo o período"]
    b = d["2021"]
    assert b["rec"] == 501 and b["recurso"] == 72 and b["inicial"] == 85.63 and b["tempo"] == 15.5
    assert b["dec"] == [["Acesso Concedido", 80.0], ["Acesso Negado", 20.0]]
    assert b["inst"] == [["1ª Instância", 100, 50.0, 40.0, 10.0]] and b["totrec"] == 100
    assert b["satisf"] == 4.23 and b["aval"] == 26 and b["no_prazo"] == 100 and b["fora"] == 0
    assert set(b) == set(BASE_L["2021"])
    assert d["2022"]["rec"] == 0 or d["2022"] != {}     # ano sem dados no painel não quebra
    assert tk["LAI_DESDE"] == "2012" and tk["LAI_INICIO"] == "15/05/2012" and tk["D_LAI"] == "06/12/2026"
    assert est == [] and avisos == []


def test_cli_cai_para_dados_abertos_quando_o_power_bi_falha(tmp_path):
    from gerar_fixture import gerar
    ent = gerar(tmp_path / "ent")
    r = subprocess.run([sys.executable, "-m", "extrator", "--fonte", "auto", "--entrada", str(ent), "--saida", str(tmp_path / "out")],
                       cwd=RAIZ / "src", capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ---------------------------------------------------------------- conexão (formato real das respostas do HAR)
class RespostaFalsa:
    def __init__(self, corpo, status=200):
        self._c, self.status_code, self.text = corpo, status, json.dumps(corpo)[:200]

    def json(self):
        return self._c

    def raise_for_status(self):
        assert self.status_code < 400


class SessaoFalsa:
    def __init__(self, conexao, auth_aceita="mwc"):
        self.c, self.headers, self.posts, self.auth_aceita = conexao, {}, [], auth_aceita

    def get(self, url, headers=None, timeout=0):
        if "/api/publico/visualizar/" in url:
            return RespostaFalsa(self.c["api"])
        assert "/explore/reports/" in url and url.startswith("https://WABI-BRAZIL-SOUTH-D-PRIMARY-redirect.analysis.windows.net".lower()) \
            or url.lower().startswith("https://wabi-brazil-south-d-primary-redirect.analysis.windows.net/explore/reports/")
        assert headers["Authorization"].startswith("EmbedToken ")
        return RespostaFalsa(self.c["models"])

    def post(self, url, headers=None, data=None, timeout=0):
        auth = (headers.get("Authorization") or "none").split(" ")[0].lower().replace("mwctoken", "mwc").replace("embedtoken", "embed")
        self.posts.append((url, auth, json.loads(data)))
        if auth != self.auth_aceita:
            return RespostaFalsa({}, 401)
        return RespostaFalsa({"results": [{"result": {"data": REAIS["res_qtd"]}}]})


@pytest.mark.parametrize("painel", ["resolveu", "lai"])
def test_conectar_le_embedurl_e_tokens_do_formato_real(painel):
    from extrator.powerbi import PainelPublico
    con = json.loads((RAIZ / "tests" / "fixtures" / "conexao_real.json").read_text(encoding="utf8"))[painel]
    p = PainelPublico(painel, sessao=SessaoFalsa(con)).conectar()
    assert len(p.report_id) == 36 and p.capacity_uri.endswith("/QueryExecutionService/automatic/public/")
    assert p.mwc == "TOKEN-MWC-DE-TESTE" and p.dataset_id and p.model_id > 0
    df = p.consultar(["FatManifestacao::Qtd Manifestações"])
    assert df.iloc[0, 0] == 6873285
    url, auth, corpo = p.s.posts[0]
    assert url.endswith("/QueryExecutionService/automatic/public/query") and auth == "mwc"
    assert corpo["modelId"] == p.model_id and corpo["queries"][0]["ApplicationContext"]["DatasetId"] == p.dataset_id


def test_autenticacao_tenta_alternativas_e_lembra_a_que_funcionou():
    from extrator.powerbi import PainelPublico
    con = json.loads((RAIZ / "tests" / "fixtures" / "conexao_real.json").read_text(encoding="utf8"))["lai"]
    p = PainelPublico("lai", sessao=SessaoFalsa(con, auth_aceita="none")).conectar()
    p.consultar(["Medidas::x"]); p.consultar(["Medidas::y"])
    assert [a for _, a, _ in p.s.posts] == ["mwc", "none", "none"]        # 1ª consulta testa; a 2ª já usa a que funcionou


def test_html_final_pelo_caminho_power_bi(tmp_path):
    """Renderiza o template com o resultado do painel falso e confere os números no HTML."""
    from extrator.render import renderizar
    d, tk_o, *_ = pbi_resolveu.extrair(PainelFalso(respostas_resolveu()), CFG, BASE_O, hoje=pd.Timestamp(2026, 12, 7))
    lai, tk_l, *_ = pbi_lai.extrair(PainelFalso(respostas_lai()), CFG, BASE_L, hoje=pd.Timestamp(2026, 12, 7), ano_minimo_fim=2026)
    tpl = (RAIZ / "templates" / "ouvidoria.template.html").read_text(encoding="utf8")
    html = renderizar(tpl, {**tk_o, **tk_l, "DADOS_JSON": d, "LAI_JSON": lai, "GERADO_EM": "teste"})
    assert "{{" not in html and "Atualizado em 10/11/2026" in html
    (tmp_path / "index.html").write_text(html, encoding="utf8")


def test_nulos_viram_none_e_nao_a_string_nan():
    df = quadro([["a", 1], [None, 2], [float("nan"), 3]], ["x", "y"])
    assert df["x"].tolist() == ["a", None, None] and vazio(df.iloc[1, 0]) and vazio(float("nan")) and vazio(pd.NA)


def test_assunto_vazio_vira_nao_informado_mesmo_com_nan():
    # simula o comportamento de pandas mais novo: o nulo chega como NaN, não como None
    r = respostas_resolveu()
    r[("DimAssunto.DescAssunto", FM + "Qtd Manifestações")] = [["TV", 439], [float("nan"), 10]]
    d, *_ = pbi_resolveu.extrair(PainelFalso(r), CFG, BASE_O, hoje=pd.Timestamp(2026, 12, 7))
    assert d["assuntos"][1] == ["Não informado", 10]
