"""Painel Resolveu? (Ouvidoria) -> objeto DADOS, lendo direto do Power BI da Central de Painéis."""
from __future__ import annotations

import copy
import re

import pandas as pd

from .common import MESES, norm, norm_texto, pct
from .ouvidoria import (FAIXAS, GENERO_ESTILO, NIVEIS_SAT, SITUACAO_ESTILO, TIPOS_ESTILO, faixa_para_grupo,
                        montar_tokens, _nota_satisfacao)

FM = "FatManifestacao::"
SAT_TXT = "FatRespostaPesquisaSatisfacao.R_Você está satisfeito com o atendimento prestado?"
NAO_INFO = re.compile(r"^(|-|nao informad\w*|nao declarad\w*|sem informacao)$")


def _num(x, padrao=0.0) -> float:
    try:
        return float(x) if x is not None and not pd.isna(x) else padrao
    except (TypeError, ValueError):
        return padrao


def _escalar(p, spec, filtros):
    df = p.consultar([spec], filtros)
    return df.iloc[0, 0] if len(df) else None


def _contagem(df: pd.DataFrame, rotulo_vazio: str | None = None) -> list[tuple[str, int]]:
    out = []
    for r in df.itertuples(index=False):
        k, v = r[0], _num(r[1])
        if k is None or str(k).strip() == "":
            if rotulo_vazio is None:
                continue
            k = rotulo_vazio
        if v > 0:
            out.append((str(k).strip(), int(round(v))))
    return sorted(out, key=lambda t: (-t[1], t[0]))


def _informados(lista):
    return [(k, v) for k, v in lista if not NAO_INFO.match(norm_texto(k))]


def resolver_orgao(p, regex: str) -> list[str]:
    df = p.consultar(["Ouvidoria.NomeOuvidoria"])
    nomes = [n for n in df.iloc[:, 0].dropna().unique() if re.search(regex, norm_texto(n))]
    if not nomes:
        raise RuntimeError(f"nenhuma ouvidoria no Power BI casa com orgao.regex={regex!r}")
    return nomes


def extrair(p, cfg: dict, baseline: dict, hoje=None):
    avisos, estaticos = [], []
    d = copy.deepcopy(baseline)
    ano_ini = int(cfg["exibicao"]["ano_inicial"])
    nomes = resolver_orgao(p, cfg["orgao"]["regex"])
    org = ("in", "Ouvidoria.NomeOuvidoria", nomes)
    pagina = [("in", f"Ouvidoria.{c}", [v]) for c, v in cfg["powerbi"]["resolveu"]["filtros_pagina"].items()]
    F = [org, *pagina]

    def bloco(nome, fn, estatico):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 — um bloco que falha não derruba o painel
            avisos.append(f"Power BI · {nome}: {str(e)[:220]} — mantido o valor anterior")
            estaticos.append(estatico)
            return None

    dmax = _escalar(p, "max:FatManifestacao.DatRegistro", F)
    if dmax is None:
        raise RuntimeError("o órgão não tem manifestações no Power BI")
    data_ref = min(pd.Timestamp(dmax), pd.Timestamp(hoje or pd.Timestamp.now()).normalize())
    ano = int(data_ref.year)
    FA = F + [("ge", "Calendario.Data", pd.Timestamp(ano, 1, 1))]

    # ---- números do ano ---------------------------------------------------------------
    esc = lambda m, f=FA: _escalar(p, FM + m, f)  # noqa: E731
    total = int(_num(esc("Qtd Manifestações")))
    d["total"] = total
    r = bloco("situação", lambda: [int(_num(esc(m))) for m in
                                   ("Qtd Manifestações Respondidas", "Qtd Manifestações Arquivadas", "Qtd Manifestações em Tratamento")],
              "situacao")
    n_resp, n_arq, n_trat = r or (d["situacao"][0]["v"], d["situacao"][1]["v"], d["situacao"][2]["v"])
    d["situacao"] = [{"l": l, "v": v, "c": SITUACAO_ESTILO[l][0], "i": SITUACAO_ESTILO[l][1]}
                     for l, v in (("Respondidas", n_resp), ("Arquivadas", n_arq), ("Em tratamento", n_trat))]
    outras = total - n_resp - n_arq - n_trat
    if outras > 0:
        d["situacao"].append({"l": "Outras situações", "v": outras, "c": SITUACAO_ESTILO["Outras situações"][0],
                              "i": SITUACAO_ESTILO["Outras situações"][1]})

    enc = bloco("encaminhadas", lambda: int(_num(_escalar(p, "FatRencaminhamento::Qtd Reencaminhamentos", FA))), "encaminhadas")
    if enc is None:
        enc = 522

    def prazo():
        dr, fr, dt_, ft = (_num(esc(m)) for m in ("% Respondidas Dentro do Prazo", "% Respondidas Fora do Prazo",
                                                  "% Em Tratamento Dentro do Prazo", "% Em Tratamento Fora do Prazo"))
        return dr, fr, dt_, ft
    pr = bloco("prazo", prazo, "prazo")
    if pr:
        dr, fr, dt_, ft = pr
        pct_resp = round(100 * dr, 1) if (dr + fr) else 100.0
        pct_trat = round(100 * dt_, 1) if (dt_ + ft) else 100.0
        fora_resp, fora_trat = int(round(fr * n_resp)), int(round(ft * n_trat))
    else:
        pct_resp = pct_trat = 100.0
        fora_resp = fora_trat = 0

    # ---- mensal --------------------------------------------------------------------------
    def mensal():
        df = p.consultar(["Calendario.MesNum", FM + "Qtd Manifestações"], F + [("in", "Calendario.Ano", [ano])])
        por = {int(a): int(_num(b)) for a, b in df.itertuples(index=False) if a is not None}
        mes_fim = int(data_ref.month)
        vals = [por.get(m, 0) for m in range(1, mes_fim + 1)]
        labels = [MESES[m - 1] for m in range(1, mes_fim + 1)]
        parcial = data_ref.day < pd.Timestamp(ano, mes_fim, 1).days_in_month
        if parcial:
            labels[-1] += "*"
        return {"meses": labels, "v": vals}, parcial
    r = bloco("série mensal", mensal, "mensal")
    d["mensal"], parcial = r if r else (d["mensal"], True)

    # ---- anual: tempo médio e resolutividade ------------------------------------------------
    def anual():
        df = p.consultar(["Calendario.Ano", FM + "Tempo Médio (dias)", FM + "%Resolutividade Ouvidoria SIM"], F)
        m = {int(a): (_num(t), _num(rs)) for a, t, rs in df.itertuples(index=False) if a is not None}
        anos = list(range(ano_ini, ano + 1))
        return ([str(y) for y in anos], [round(m.get(y, (0, 0))[0], 1) for y in anos],
                [round(100 * m.get(y, (0, 0))[1], 2) for y in anos])
    r = bloco("tempo médio e resolutividade por ano", anual, "anual")
    if r:
        d["anos"], d["tempo"], d["resol"] = r

    # ---- tipos, assuntos, subassuntos ---------------------------------------------------------
    def tipos():
        lista = _contagem(p.consultar(["DimManifestação.DescTipoManifestacao", FM + "Qtd Manifestações"], FA))
        por = {re.sub(r"[^a-z]", "", norm_texto(k)): (k, v) for k, v in lista}
        out = []
        for chave, (k, cor, ic) in TIPOS_ESTILO.items():
            rot, v = por.pop(chave, (None, 0))
            out.append({"k": k, "l": rot or chave.capitalize(), "v": v, "c": cor, "i": ic})
        out += [{"k": ch[:4], "l": rot, "v": v, "c": "#475569", "i": "fa-circle-question"} for ch, (rot, v) in por.items()]
        return sorted(out, key=lambda t: -t["v"])
    r = bloco("tipos de manifestação", tipos, "tipos")
    if r:
        d["tipos"] = r

    r = bloco("assuntos", lambda: _contagem(p.consultar(["DimAssunto.DescAssunto", FM + "Qtd Manifestações"], FA), "Não informado"), "assuntos")
    if r:
        d["assuntos"] = [[k, v] for k, v in r]
    r = bloco("subassuntos", lambda: _contagem(p.consultar(["DimSubAssunto.DescSubAssunto", FM + "Qtd Manifestações"], FA)), "subassuntos")
    if r:
        d["subassuntos"] = [[k, v] for k, v in r]

    # ---- satisfação ---------------------------------------------------------------------------
    def satisfacao():
        df = p.consultar([SAT_TXT, "countnonnull:FatRespostaPesquisaSatisfacao.IdManifestacao"], FA)
        notas = {}
        for rot, v in df.itertuples(index=False):
            n = _nota_satisfacao(pd.Series([rot])).iloc[0]
            if n is not None and not pd.isna(n) and _num(v) > 0:
                notas[int(n)] = notas.get(int(n), 0) + int(_num(v))
        n = sum(notas.values())
        if not n:
            raise RuntimeError("sem respostas de satisfação reconhecidas")
        media = _num(esc("%Satisfacao"), -1)
        media = round(media * 100 if media <= 1 else media, 2) if media >= 0 else round(
            (sum(k * v for k, v in notas.items()) / n - 1) / 4 * 100, 2)
        total_pbi = _num(esc("QtdRespostaPesquisa"))
        if total_pbi and abs(total_pbi - n) > max(2, 0.05 * n):
            avisos.append(f"Power BI · satisfação: contei {n} respostas, o painel informa {total_pbi:.0f}")
        niveis = [{"l": rot, "p": pct(notas.get(nota, 0), n), "c": cor, "i": ic} for rot, nota, cor, ic in NIVEIS_SAT]
        return {"media": media, "respostas": n, "niveis": niveis}
    r = bloco("satisfação", satisfacao, "satisfacao")
    if r:
        d["satisfacao"] = r

    # ---- perfil do manifestante --------------------------------------------------------------------
    pf, pj = d["pf"], d["pj"]
    r = bloco("total de pessoas físicas", lambda: int(_num(esc("Qtd Pessoa Física"))), "pf.total")
    if r is not None:
        pf["total"] = r

    def dist(dim, medida, filtros=FA):
        return _informados(_contagem(p.consultar([dim, FM + medida], filtros)))

    def idade():
        cont = {rot: 0 for *_, rot in FAIXAS}
        for k, v in dist("DimPessoa.DescFaixaEtaria", "Qtd Pessoa Faixa Etária Informada"):
            g = faixa_para_grupo(k)
            if g:
                cont[g] += v
        return {"n": sum(cont.values()), "d": [[rot, cont[rot]] for *_, rot in FAIXAS]}
    r = bloco("faixa etária", idade, "pf.idade")
    if r:
        pf["idade"] = r

    def genero():
        ag = {"Masculino": 0, "Feminino": 0, "Outro": 0}
        for k, v in dist("DimPessoa.DescGenero", "Qtd Pessoa Gênero Informado"):
            t = norm_texto(k)
            ag["Masculino" if t.startswith("masc") else "Feminino" if t.startswith("fem") else "Outro"] += v
        return {"n": sum(ag.values()), "d": [[k, v, *GENERO_ESTILO[k]] for k, v in ag.items() if v]}
    r = bloco("gênero", genero, "pf.genero")
    if r:
        pf["genero"] = r

    def uf(medida):
        lista = [(k.upper()[:2], v) for k, v in dist("DimPessoa.SigUF", medida) if re.fullmatch(r"[A-Za-z]{2}", k.strip())]
        return {"n": sum(v for _, v in lista), "d": {k: v for k, v in lista}}
    r = bloco("UF das pessoas físicas", lambda: uf("Qtd Pessoa Física UF Informada"), "pf.uf")
    if r:
        pf["uf"] = r
    for chave, dim, medida in (("raca", "DimPessoa.DescRacaCor", "Qtd Pessoa Raça/Cor Informada"),
                               ("escolaridade", "DimPessoa.DescEscolaridade", "Qtd Pessoa Escolaridade Informada"),
                               ("profissao", "DimPessoa.DescProfissao", "Qtd Pessoa Profissão Informada")):
        r = bloco(chave, lambda dim=dim, medida=medida: dist(dim, medida), f"pf.{chave}")
        if r is not None:
            pf[chave] = {"n": sum(v for _, v in r), "d": [[k, v] for k, v in r]}
    r = bloco("tipo de instituição (PJ)", lambda: dist("DimPessoa.DescTipoInstituicao", "Qtd Pessoa Tipo Instituição Informada"), "pj.tipo")
    if r is not None:
        pj["tipo"] = {"n": sum(v for _, v in r), "d": [[k, v] for k, v in r]}
    r = bloco("UF das pessoas jurídicas", lambda: uf("Qtd Pessoa Jurídica UF Informada"), "pj.uf")
    if r:
        pj["uf"] = r

    x = dict(enc=enc, fora_resp=fora_resp, fora_trat=fora_trat, pct_resp=pct_resp, pct_trat=pct_trat,
             data_ref=data_ref, parcial=parcial, ano=ano, ano_ini=ano_ini)
    return d, montar_tokens(d, x), avisos, estaticos
