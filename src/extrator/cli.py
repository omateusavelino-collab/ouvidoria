"""Linha de comando: baixa os dados abertos da CGU, calcula os indicadores e gera o painel."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import zoneinfo
from datetime import datetime

import pandas as pd
import yaml

from . import lai as lai_mod
from . import ouvidoria as ouv_mod
from . import pbi_lai, pbi_resolveu
from .powerbi import PainelPublico
from .common import csvs_do_zip, ler_csv_filtrado, norm_texto
from .render import renderizar

RAIZ = pathlib.Path(__file__).resolve().parents[2]
COL_ORGAO = ("nome_orgao", "orgaodestinatario", "orgao_destinatario", "orgaopedido", "orgao")


def _ler_fontes(fontes: list[tuple[str, bytes]], col_orgao, regex) -> pd.DataFrame:
    partes = []
    for nome, raw in fontes:
        for nome_csv, conteudo in csvs_do_zip(raw):
            if "solicitante" in norm_texto(nome_csv):
                continue
            df = ler_csv_filtrado(conteudo, col_orgao, regex)
            print(f"  {nome_csv}: {len(df)} linhas do órgão")
            partes.append(df)
    return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame()


def coletar_online(cfg: dict, cache: pathlib.Path):
    from .fetch import baixar, url_ouvidoria
    rx = cfg["orgao"]["regex"]
    print("Ouvidoria: descobrindo/baixando arquivo…")
    url = url_ouvidoria(cfg["fontes"]["ouvidoria"])
    raw = baixar(url, cache / "ouvidoria.zip")
    ouv = _ler_fontes([("ouvidoria", raw)], COL_ORGAO, rx)

    L = cfg["fontes"]["lai"]
    ano_atual = datetime.now().year
    pedidos, recursos = [], []
    for ano in range(int(L["baixar_desde"]), ano_atual + 1):
        for tipo, tpl, destino in (("pedidos", L["pedidos_url"], pedidos), ("recursos", L["recursos_url"], recursos)):
            url = tpl.format(ano=ano)
            try:
                raw = baixar(url, cache / f"{tipo}_{ano}.zip")
            except FileNotFoundError:
                print(f"  (sem arquivo para {tipo} {ano}: {url})")
                continue
            print(f"LAI {tipo} {ano}")
            destino.append((url, raw))
    ped = _ler_fontes(pedidos, COL_ORGAO, rx)
    rec = _ler_fontes(recursos, ("orgaopedido", "orgao_pedido", "orgaodestinatario"), rx)
    return ouv, ped, rec


def coletar_local(pasta: pathlib.Path, cfg: dict):
    rx = cfg["orgao"]["regex"]
    def le(prefixo, col):
        arqs = [(p.name, p.read_bytes()) for p in sorted(pasta.glob(f"{prefixo}*")) if p.suffix.lower() in (".csv", ".zip")]
        return _ler_fontes(arqs, col, rx) if arqs else pd.DataFrame()
    return (le("ouvidoria", COL_ORGAO), le("pedidos", COL_ORGAO),
            le("recursos", ("orgaopedido", "orgao_pedido", "orgaodestinatario")))


def resumo_diagnostico(ouv: pd.DataFrame) -> str:
    linhas = ["### Valores distintos nas colunas-chave (use para ajustar `config.yaml`)", ""]
    for col in ("situacao", "tipo_manifestacao", "satisfacao", "demanda_atendida", "faixa_etaria", "formulario", "servico"):
        if col in ouv.columns:
            vc = ouv[col].fillna("(vazio)").value_counts().head(12)
            linhas.append(f"- **{col}**: " + "; ".join(f"{k} ({v})" for k, v in vc.items()))
    linhas.append(f"- **colunas**: {', '.join(ouv.columns)}")
    return "\n".join(linhas)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default=str(RAIZ / "config.yaml"))
    ap.add_argument("--fonte", choices=["auto", "powerbi", "abertos"], help="sobrescreve powerbi.usar do config.yaml")
    ap.add_argument("--entrada", help="pasta com ouvidoria*.csv|zip, pedidos*.csv|zip, recursos*.csv|zip (modo offline)")
    ap.add_argument("--saida", default=str(RAIZ / "docs"))
    ap.add_argument("--cache", default=str(RAIZ / ".cache"))
    a = ap.parse_args(argv)

    cfg = yaml.safe_load(pathlib.Path(a.config).read_text(encoding="utf8"))
    saida = pathlib.Path(a.saida)
    (saida / "data").mkdir(parents=True, exist_ok=True)

    base_o = json.loads((RAIZ / "data" / "baseline_ouvidoria.json").read_text(encoding="utf8"))
    base_l = json.loads((RAIZ / "data" / "baseline_lai.json").read_text(encoding="utf8"))
    fonte = a.fonte or ("abertos" if a.entrada else cfg.get("powerbi", {}).get("usar", "auto"))

    res_o = res_l = None
    origem = {}
    notas = []
    if fonte in ("auto", "powerbi"):
        for nome in ("resolveu", "lai"):
            try:
                print(f"Power BI · {nome}: conectando…")
                painel = PainelPublico(cfg["powerbi"][nome]["slug"]).conectar()
                if nome == "resolveu":
                    res_o = pbi_resolveu.extrair(painel, cfg, base_o)
                else:
                    ano_o = int(res_o[1]["ANO_FIM"]) if res_o else None
                    res_l = pbi_lai.extrair(painel, cfg, base_l, ano_minimo_fim=ano_o)
                origem[nome] = "powerbi"
            except Exception as e:  # noqa: BLE001
                msg = f"Power BI · {nome} indisponível: {str(e)[:300]}"
                print("AVISO:", msg, file=sys.stderr)
                notas.append(msg)
                if fonte == "powerbi":
                    raise
    ouv = ped = rec = pd.DataFrame()
    if res_o is None or res_l is None:
        print("Dados abertos: baixando/lendo…")
        ouv, ped, rec = (coletar_local(pathlib.Path(a.entrada), cfg) if a.entrada
                         else coletar_online(cfg, pathlib.Path(a.cache)))
        if ouv.empty or ped.empty:
            print("ERRO: nenhuma linha do órgão encontrada. Confira orgao.regex no config.yaml.", file=sys.stderr)
            return 2
        if res_o is None:
            res_o = ouv_mod.calcular(ouv, cfg, base_o); origem["resolveu"] = "dados abertos"
        if res_l is None:
            res_l = lai_mod.calcular(ped, rec, cfg, base_l, ano_minimo_fim=int(res_o[1]["ANO_FIM"])); origem["lai"] = "dados abertos"
    dados, tk_o, av_o, est_o = res_o
    lai, tk_l, av_l, est_l = res_l

    agora = datetime.now(zoneinfo.ZoneInfo("America/Sao_Paulo"))
    tokens = {**tk_o, **tk_l, "DADOS_JSON": dados, "LAI_JSON": lai, "GERADO_EM": agora.strftime("%d/%m/%Y %H:%M")}
    tpl = (RAIZ / "templates" / "ouvidoria.template.html").read_text(encoding="utf8")
    (saida / "index.html").write_text(renderizar(tpl, tokens), encoding="utf8")

    meta = {"gerado_em": agora.isoformat(), "data_referencia_ouvidoria": tk_o["D_RES"], "data_referencia_lai": tk_l["D_LAI"],
            "fonte": origem, "linhas": {"ouvidoria": len(ouv), "pedidos": len(ped), "recursos": len(rec)},
            "secoes_estaticas_da_baseline": sorted(set(est_o + est_l)), "avisos": notas + av_o + av_l}
    (saida / "data" / "ouvidoria.json").write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf8")
    (saida / "data" / "lai.json").write_text(json.dumps(lai, ensure_ascii=False, indent=1), encoding="utf8")
    (saida / "data" / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf8")

    md = [f"## Painel Ouvidoria/LAI — {agora:%d/%m/%Y %H:%M}", "",
          f"- Ouvidoria até **{tk_o['D_RES']}** · {dados['total']} manifestações em {tk_o['ANO_FIM']}",
          f"- LAI até **{tk_l['D_LAI']}** · {lai[tk_o['ANO_FIM']]['rec']} pedidos em {tk_o['ANO_FIM']}", ""]
    if meta["avisos"]:
        md += ["### Avisos", *[f"- {x}" for x in meta["avisos"]], ""]
    md.insert(2, f"- Fonte: Resolveu? = **{origem['resolveu']}** · LAI = **{origem['lai']}**")
    if not ouv.empty:
        md.append(resumo_diagnostico(ouv))
    texto = "\n".join(md)
    print(texto)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as f:
            f.write(texto + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
