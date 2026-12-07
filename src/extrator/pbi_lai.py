"""Painel LAI (pedidos de acesso à informação) -> objeto LAI, lendo direto do Power BI da Central de Painéis."""
from __future__ import annotations

import copy
import re

import pandas as pd

from .common import fmt_data, norm_texto, pct
from .lai import TODO, ORDEM_INST
from .powerbi import vazio

CAL, MED, MAN, REC, ORG, REF = ("0001_dim_calendario", "Medidas", "0010_dim_manifestacao", "0030_dim_recursos",
                                "0050_dim_ouvidoria", "0003_data_da_carga_e_de_referencia")
FILTRO_PERIODO = ("in", "__filtro_data.Parâmetro_do_slicer Campos", ["'0150_slicer_periodos_especial'[DatRegistro]"])


def _num(x, padrao=0.0) -> float:
    try:
        return padrao if vazio(x) else float(x)
    except (TypeError, ValueError):
        return padrao


def _inteiro_se_possivel(x: float):
    return int(x) if float(x).is_integer() else round(float(x), 1)


def _percentuais(pares: list[tuple[str, float]], top: int | None = None):
    pares = [(k, v) for k, v in pares if not vazio(k) and str(k).strip() and v > 0]
    tot = sum(v for _, v in pares)
    if not tot:
        return []
    lista = sorted(((str(k).strip(), pct(v, tot)) for k, v in pares), key=lambda t: (-t[1], t[0]))
    return [[k, v] for k, v in (lista[:top] if top else lista)]


def extrair(p, cfg: dict, baseline: dict, hoje=None, ano_minimo_fim: int | None = None):
    avisos, estaticos = [], []
    ex = cfg["exibicao"]
    nomes = [n for n in p.consultar([f"{ORG}.NomOuvidoria"]).iloc[:, 0].dropna().unique()
             if re.search(cfg["orgao"]["regex"], norm_texto(n))]
    if not nomes:
        raise RuntimeError(f"nenhum órgão no Painel LAI casa com orgao.regex={cfg['orgao']['regex']!r}")
    BASE = [FILTRO_PERIODO, ("notnull", f"{CAL}.NumAno"), ("in", f"{ORG}.NomOuvidoria", nomes)]

    ref = p.consultar([f"max:{REF}.DatReferencia"]).iloc[0, 0]
    primeiro = p.consultar([f"min:{MAN}.DatRegistro"], BASE).iloc[0, 0]
    if vazio(primeiro):
        raise RuntimeError("o órgão não tem pedidos no Painel LAI")
    data_ref = min(pd.Timestamp(ref), pd.Timestamp(hoje or pd.Timestamp.now()).normalize()) if not vazio(ref) \
        else pd.Timestamp(hoje or pd.Timestamp.now()).normalize()
    ano_fim = max(int(data_ref.year), int(ano_minimo_fim or 0))
    anos = list(range(int(ex["ano_inicial"]), ano_fim + 1))

    def porano(medidas: list[str], dims: list[str] = (), filtros=BASE) -> pd.DataFrame:
        """Consulta agrupada por ano (+ dimensões); devolve DataFrame com 'ano' inteiro."""
        sel = [f"{CAL}.NumAno", *dims, *medidas]
        df = p.consultar(sel, filtros)
        df = df[df.iloc[:, 0].map(lambda x: not vazio(x))].copy()
        df[df.columns[0]] = df.iloc[:, 0].astype(int)
        return df

    def tentar(nome, fn, estatico):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            avisos.append(f"Power BI · LAI · {nome}: {str(e)[:220]} — mantido o valor anterior")
            estaticos.append(estatico)
            return None

    # medidas simples por ano ------------------------------------------------------------------------
    simples = {"rec": f"{MED}::pedidos_qtd", "resp": f"{MED}::pedidos_qtd_respondidos",
               "tempo": f"{MED}::pedidos_tempo_medio_resposta", "solic": f"{MED}::solicitantes_qtd",
               "satisf": f"{MED}::avaliacoes_media", "aval": f"{MED}::avaliacoes_qtd",
               "no_prazo_q": f"{MED}::pedidos_qtd_no_prazo", "fora_q": f"{MED}::pedidos_qtd_fora_prazo"}
    tab: dict[str, dict] = {str(y): {} for y in anos}
    tab[TODO] = {}
    for chave, medida in simples.items():
        def f(chave=chave, medida=medida):
            df = porano([medida])
            for a, v in df.itertuples(index=False):
                if str(a) in tab:
                    tab[str(a)][chave] = v
            tab[TODO][chave] = p.consultar([medida], BASE).iloc[0, 0]
        tentar(chave, f, f"lai.{chave}")

    def recurso():
        df = porano([f"{MED}::pedidos_qtd"], [f"{MAN}.DescTemRecurso"])
        for a, rot, v in df.itertuples(index=False):
            if "recurso" in norm_texto(rot) and "chegaram" in norm_texto(rot) and str(a) in tab:
                tab[str(a)]["recurso"] = v
        r = p.consultar([f"{MAN}.DescTemRecurso", f"{MED}::pedidos_qtd"], BASE)
        tab[TODO]["recurso"] = sum(_num(v) for rot, v in r.itertuples(index=False) if "chegaram" in norm_texto(rot))
    tentar("pedidos com recurso", recurso, "lai.recurso")

    # distribuições -------------------------------------------------------------------------------------
    grupos: dict[str, dict] = {k: {} for k in ("dec", "ass", "recdec", "inst")}

    def dist(chave, dim, medida):
        df = porano([medida], [dim])
        for a, rot, v in df.itertuples(index=False):
            grupos[chave].setdefault(str(a), []).append((rot, _num(v)))
        r = p.consultar([dim, medida], BASE)
        grupos[chave][TODO] = [(rot, _num(v)) for rot, v in r.itertuples(index=False)]
    tentar("decisões", lambda: dist("dec", f"{MAN}.DescAvaliacaoManifestacao", f"{MED}::pedidos_qtd_respondidos"), "lai.dec")
    tentar("assuntos", lambda: dist("ass", f"{MAN}.DescAssunto", f"{MED}::pedidos_qtd_com_assunto"), "lai.ass")
    tentar("decisões dos recursos", lambda: dist("recdec", f"{REC}.DescTipoRespostaRecurso", f"{MED}::recursos_qtd_respondidos"), "lai.recdec")

    def instancias():
        m = f"{MED}::pedidos_qtd_com_recursos_respondidos"
        df = p.consultar([f"{CAL}.NumAno", f"{REC}.DescInstanciaRecurso", f"{REC}.DescCategoriaDecisao", m], BASE)
        for a, inst, cat, v in df.itertuples(index=False):
            if not vazio(a):
                grupos["inst"].setdefault(str(int(a)), []).append((inst, cat, _num(v)))
        r = p.consultar([f"{REC}.DescInstanciaRecurso", f"{REC}.DescCategoriaDecisao", m], BASE)
        grupos["inst"][TODO] = [(i, c, _num(v)) for i, c, v in r.itertuples(index=False)]
    tentar("recursos por instância", instancias, "lai.inst")

    # monta o objeto LAI ------------------------------------------------------------------------------------
    out = {}
    for ano in [str(y) for y in anos] + [TODO]:
        b = copy.deepcopy(baseline.get(ano) or baseline.get("2026") or {})
        t = tab[ano]
        n = int(_num(t.get("rec")))
        zero = n == 0 and "rec" in t
        if "rec" in t:
            b["rec"], b["resp"] = n, int(_num(t.get("resp")))
            b["tempo"] = round(_num(t.get("tempo")), 1)
            b["solic"] = int(_num(t.get("solic")))
            b["recurso"] = int(_num(t.get("recurso")))
            b["inicial"] = round(100 - pct(b["recurso"], n), 2) if n else 100.0
        if "satisf" in t:
            b["satisf"], b["aval"] = round(_num(t.get("satisf")), 2), int(_num(t.get("aval")))
        if "no_prazo_q" in t or "fora_q" in t:
            nq, fq = _num(t.get("no_prazo_q")), _num(t.get("fora_q"))
            pr = pct(nq, nq + fq, 1) if (nq + fq) else 100.0
            b["no_prazo"], b["fora"] = _inteiro_se_possivel(pr), _inteiro_se_possivel(round(100 - pr, 1))
        if ano in grupos["dec"]:
            b["dec"] = _percentuais(grupos["dec"][ano], ex["top_decisoes_lai"])
        if ano in grupos["ass"]:
            b["ass"] = _percentuais(grupos["ass"][ano], ex["top_assuntos_lai"])
        if ano in grupos["recdec"]:
            b["recdec"] = _percentuais(grupos["recdec"][ano])
            b["totrec"] = int(sum(v for _, v in grupos["recdec"][ano]))
        if ano in grupos["inst"]:
            por = {}
            for inst, cat, v in grupos["inst"][ano]:
                por.setdefault(inst, {})[norm_texto("" if vazio(cat) else cat)] = por.get(inst, {}).get(norm_texto("" if vazio(cat) else cat), 0) + v
            linhas = []
            for inst, c in por.items():
                tot = sum(c.values())
                if not tot:
                    continue
                mant = sum(v for k, v in c.items() if k.startswith("mantem"))
                par = sum(v for k, v in c.items() if "parcial" in k)
                rev = sum(v for k, v in c.items() if k.startswith("reverte") and "parcial" not in k)
                linhas.append([str(inst), int(tot), pct(mant, tot), pct(rev, tot), pct(par, tot)])
            linhas.sort(key=lambda r: (ORDEM_INST.index(norm_texto(r[0])) if norm_texto(r[0]) in ORDEM_INST else 99, r[0]))
            b["inst"] = linhas
        if zero:
            b.update(rec=0, resp=0, dec=[], ass=[], recdec=[], inst=[], totrec=0)
        out[ano] = b

    um = [y for y in anos if out[str(y)].get("aval") == 1]
    tokens = {"D_LAI": fmt_data(data_ref), "D_LAI_CURTA": fmt_data(data_ref, True),
              "LAI_INICIO": fmt_data(pd.Timestamp(primeiro)), "LAI_DESDE": str(pd.Timestamp(primeiro).year),
              "SAT_LAI_NOTA": f" · {um[0]} tem apenas 1 avaliação" if len(um) == 1 else "",
              "LAI_ANOS_JSON": [str(y) for y in anos]}
    return out, tokens, avisos, estaticos
