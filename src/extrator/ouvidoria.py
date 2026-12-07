"""Calcula o objeto DADOS (Painel Resolveu?) a partir das manifestações de Ouvidoria já filtradas por órgão."""
from __future__ import annotations

import calendar
import copy
import re

import pandas as pd

from .common import (MESES, MESES_NOME, achar_coluna, contagem_ordenada, datas, fmt_br, fmt_data,
                     norm_texto, numero, pct)

TIPOS_ESTILO = {  # chave, cor, ícone (mesmos do HTML original)
    "solicitacao": ("sol", "#1351B4", "fa-hand"),
    "denuncia": ("den", "#dc2626", "fa-triangle-exclamation"),
    "reclamacao": ("rec", "#d98a0b", "fa-face-frown"),
    "elogio": ("elo", "#16804a", "fa-thumbs-up"),
    "sugestao": ("sug", "#7439b8", "fa-lightbulb"),
    "simplifique": ("sim", "#0b6f85", "fa-wand-magic-sparkles"),
}
SITUACAO_ESTILO = {
    "Respondidas": ("#16804a", "fa-reply"),
    "Arquivadas": ("#5d6b7a", "fa-box-archive"),
    "Em tratamento": ("#d98a0b", "fa-hourglass-half"),
    "Outras situações": ("#8a94a3", "fa-ellipsis"),
}
NIVEIS_SAT = [  # (rótulo, nota, cor, ícone)
    ("Muito satisfeito", 5, "#16804a", "fa-face-grin-beam"),
    ("Satisfeito", 4, "#5bb06a", "fa-face-smile"),
    ("Regular", 3, "#d9a50b", "fa-face-meh"),
    ("Insatisfeito", 2, "#e8763d", "fa-face-frown"),
    ("Muito insatisfeito", 1, "#dc2626", "fa-face-angry"),
]
GENERO_ESTILO = {"Masculino": ("#1f5f86", "fa-person"), "Feminino": ("#2e9b8f", "fa-person-dress"), "Outro": ("#7439b8", "fa-user")}
FAIXAS = [(0, 19, "0–19 anos"), (20, 39, "20–39 anos"), (40, 59, "40–59 anos"), (60, 79, "60–79 anos"), (80, 200, "80 anos ou mais")]
NAO_INFO = re.compile(r"nao informad|nao declarad|sem informacao|nao se aplica|^$|^-$|nao identificad", re.I)

COLS = {
    "data_registro": ("data_registro", "dt_registro"),
    "data_prazo": ("data_prazo_resposta", "prazo_resposta", "data_prazo"),
    "data_resposta": ("data_resposta",),
    "faixa_etaria": ("faixa_etaria",),
    "raca": ("raca_cor", "raca"),
    "genero": ("genero", "sexo"),
    "uf_manifestante": ("uf_do_municipio_manifestante", "uf_municipio_manifestante", "uf_manifestante"),
    "tipo": ("tipo_manifestacao", "tipo_de_manifestacao"),
    "assunto": ("assunto",),
    "subassunto": ("subassunto", "sub_assunto"),
    "dias": ("dias_para_resolucao", "dias_resolucao"),
    "atraso": ("dias_de_atraso", "dias_atraso"),
    "situacao": ("situacao",),
    "demanda": ("demanda_atendida", "resolutividade"),
    "satisfacao": ("satisfacao", "grau_de_satisfacao"),
    "escolaridade": ("escolaridade",),
    "profissao": ("profissao", "ocupacao"),
    "tipo_pessoa": ("tipo_manifestante", "tipo_de_pessoa", "tipo_pessoa"),
    "tipo_pj": ("tipo_pessoa_juridica", "tipo_de_pessoa_juridica", "tipo_pj"),
}


def _c(df, chave):
    return achar_coluna(df, *COLS[chave])


def _valido(serie: pd.Series) -> pd.Series:
    s = serie.astype("string").str.strip()
    return s[s.notna() & ~s.map(lambda x: bool(NAO_INFO.search(norm_texto(x))) if isinstance(x, str) else True)]


def _dist(serie: pd.Series, top: int | None = None):
    v = _valido(serie)
    lista = contagem_ordenada(v)
    return len(v), (lista[:top] if top else lista)


def _bate(texto: pd.Series, padroes: list[str]) -> pd.Series:
    t = texto.fillna("").map(norm_texto)
    rx = "|".join(re.escape(p) for p in padroes)
    return t.str.contains(rx, regex=True)


def _nota_satisfacao(serie: pd.Series) -> pd.Series:
    def conv(x):
        if not isinstance(x, str) or not x.strip():
            return None
        t = norm_texto(x)
        m = re.fullmatch(r"([1-5])(?:[.,]0+)?", t)
        if m:
            return int(m.group(1))
        if "muito insatisf" in t:
            return 1
        if "insatisf" in t:
            return 2
        if "muito satisf" in t:
            return 5
        if "regular" in t or "neutr" in t:
            return 3
        if "satisf" in t:
            return 4
        return None
    return serie.map(conv)


def calcular(df: pd.DataFrame, cfg: dict, baseline: dict, hoje=None):
    """Retorna (DADOS, tokens, avisos, estaticos)."""
    avisos, estaticos = [], []
    d = copy.deepcopy(baseline)

    c_reg = _c(df, "data_registro")
    if not c_reg:
        raise RuntimeError(f"coluna de data de registro não encontrada. Colunas: {list(df.columns)}")
    df = df.copy()
    df["_reg"] = datas(df[c_reg])
    df = df[df["_reg"].notna()]
    if df.empty:
        raise RuntimeError("nenhuma manifestação com data de registro válida para o órgão informado")

    hoje = pd.Timestamp(hoje or pd.Timestamp.now())
    data_ref = min(df["_reg"].max(), hoje.normalize())
    ano = int(data_ref.year)
    ano_ini = int(cfg["exibicao"]["ano_inicial"])

    c_resp = _c(df, "data_resposta")
    c_prazo = _c(df, "data_prazo")
    c_dias = _c(df, "dias")
    c_atr = _c(df, "atraso")
    c_sit = _c(df, "situacao")
    df["_resp"] = datas(df[c_resp]) if c_resp else pd.NaT
    df["_prazo"] = datas(df[c_prazo]) if c_prazo else pd.NaT
    df["_ano"] = df["_reg"].dt.year
    a = df[df["_ano"] == ano]
    total = len(a)

    # ---- situação -----------------------------------------------------------------
    sit_cfg = cfg["ouvidoria"]["situacao"]
    if c_sit:
        sit = a[c_sit]
        m_resp, m_arq, m_trat = (_bate(sit, sit_cfg[k]) for k in ("respondidas", "arquivadas", "em_tratamento"))
        m_arq = m_arq & ~m_resp
        m_trat = m_trat & ~m_resp & ~m_arq
        n_resp, n_arq, n_trat = int(m_resp.sum()), int(m_arq.sum()), int(m_trat.sum())
        outras = total - n_resp - n_arq - n_trat
        d["situacao"] = [{"l": l, "v": v, "c": SITUACAO_ESTILO[l][0], "i": SITUACAO_ESTILO[l][1]}
                         for l, v in (("Respondidas", n_resp), ("Arquivadas", n_arq), ("Em tratamento", n_trat)) if True]
        if outras > 0:
            d["situacao"].append({"l": "Outras situações", "v": outras, "c": SITUACAO_ESTILO["Outras situações"][0],
                                  "i": SITUACAO_ESTILO["Outras situações"][1]})
            avisos.append(f"{outras} manifestações com situação fora das regras de config.yaml (ouvidoria.situacao). "
                          f"Valores vistos: {contagem_ordenada(sit)[:8]}")
    else:
        avisos.append("coluna 'situação' não encontrada; situação mantida da baseline")
        estaticos.append("situacao")
        m_resp = pd.Series(False, index=a.index); m_trat = m_resp
        n_resp, n_arq, n_trat = (x["v"] for x in d["situacao"][:3])
    d["total"] = total

    # ---- encaminhadas a outros órgãos -------------------------------------------------
    enc = None
    enc_cfg = cfg["ouvidoria"]["encaminhadas"]
    for nome in enc_cfg["colunas"]:
        col = achar_coluna(a, nome)
        if col:
            n = int(_bate(a[col], enc_cfg["padrao"]).sum())
            if n > 0:
                enc = n
                break
    if enc is None:
        avisos.append("não achei manifestações 'encaminhadas' nas colunas configuradas; valor mantido da baseline (522)")
        estaticos.append("encaminhadas")
        enc = 522

    # ---- série mensal ---------------------------------------------------------------
    mes_fim = int(data_ref.month)
    ultimo_dia = calendar.monthrange(ano, mes_fim)[1]
    parcial = data_ref.day < ultimo_dia
    por_mes = a.groupby(a["_reg"].dt.month).size()
    vals = [int(por_mes.get(m, 0)) for m in range(1, mes_fim + 1)]
    labels = [MESES[m - 1] for m in range(1, mes_fim + 1)]
    if parcial:
        labels[-1] += "*"
    d["mensal"] = {"meses": labels, "v": vals}

    # ---- tempo médio e resolutividade por ano ---------------------------------------------
    anos = [str(y) for y in range(ano_ini, ano + 1)]
    dias = numero(df[c_dias]) if c_dias else (df["_resp"] - df["_reg"]).dt.days
    df["_dias"] = dias
    tempo, resol = [], []
    c_dem = _c(df, "demanda")
    for y in range(ano_ini, ano + 1):
        g = df[(df["_ano"] == y) & df["_resp"].notna()]
        tempo.append(round(float(g["_dias"].mean()), 1) if len(g) and g["_dias"].notna().any() else 0.0)
        if c_dem:
            dm = df[(df["_ano"] == y)][c_dem].dropna().map(norm_texto)
            dm = dm[dm != ""]
            resol.append(round(100.0 * dm.str.startswith("sim").sum() / len(dm), 2) if len(dm) else 0.0)
    d["anos"], d["tempo"] = anos, tempo
    if c_dem:
        d["resol"] = resol
    else:
        avisos.append("coluna 'demanda atendida' não encontrada; resolutividade mantida da baseline")
        estaticos.append("resolutividade")

    # ---- tipos ----------------------------------------------------------------------
    c_tipo = _c(a, "tipo")
    if c_tipo:
        cont = dict(contagem_ordenada(a[c_tipo]))
        por_chave = {}
        for rotulo, v in cont.items():
            chave = re.sub(r"[^a-z]", "", norm_texto(rotulo))
            por_chave[chave] = (rotulo, v)
        tipos = []
        for chave, (k, cor, ic) in TIPOS_ESTILO.items():
            rot, v = por_chave.pop(chave, (None, 0))
            if rot is None:
                rot = {"solicitacao": "Solicitação", "denuncia": "Denúncia", "reclamacao": "Reclamação", "elogio": "Elogio",
                       "sugestao": "Sugestão", "simplifique": "Simplifique"}[chave]
            tipos.append({"k": k, "l": rot, "v": v, "c": cor, "i": ic})
        for chave, (rot, v) in por_chave.items():
            tipos.append({"k": chave[:4], "l": rot, "v": v, "c": "#475569", "i": "fa-circle-question"})
        d["tipos"] = sorted(tipos, key=lambda t: -t["v"])
    else:
        avisos.append("coluna 'tipo manifestação' não encontrada; tipos mantidos da baseline"); estaticos.append("tipos")

    # ---- assuntos e subassuntos ----------------------------------------------------------
    c_ass = _c(a, "assunto")
    if c_ass:
        d["assuntos"] = [[k, v] for k, v in contagem_ordenada(a[c_ass], vazio="Não informado")]
    else:
        avisos.append("coluna 'assunto' não encontrada; assuntos mantidos da baseline"); estaticos.append("assuntos")
    c_sub = _c(a, "subassunto")
    if c_sub:
        d["subassuntos"] = [[k, v] for k, v in contagem_ordenada(a[c_sub])]
    else:
        avisos.append("a base aberta não traz 'subassunto'; ranking de subassuntos mantido da baseline")
        estaticos.append("subassuntos")

    # ---- satisfação --------------------------------------------------------------------
    c_sat = _c(a, "satisfacao")
    if c_sat:
        notas = _nota_satisfacao(a[c_sat]).dropna().astype(int)
        n = len(notas)
        if n:
            niveis = []
            for rot, nota, cor, ic in NIVEIS_SAT:
                niveis.append({"l": rot, "p": pct(int((notas == nota).sum()), n), "c": cor, "i": ic})
            media = round((notas.mean() - 1) / 4 * 100, 2)   # reproduz o painel: (média-1)/4
            d["satisfacao"] = {"media": media, "respostas": n, "niveis": niveis}
        else:
            avisos.append("nenhuma resposta de satisfação reconhecida no ano; baseline mantida"); estaticos.append("satisfacao")
    else:
        avisos.append("coluna 'satisfação' não encontrada; baseline mantida"); estaticos.append("satisfacao")

    # ---- perfil do manifestante ------------------------------------------------------------
    pf = d["pf"]
    c_tp = _c(a, "tipo_pessoa")
    if c_tp:
        tp = a[c_tp].fillna("").map(norm_texto)
        pf["total"] = int(tp.str.contains("fisica").sum())
        pj_n = int(tp.str.contains("juridica").sum())
        base_pf = a[tp.str.contains("fisica")]
    else:
        base_pf, pj_n = a, None
        avisos.append("a base aberta não distingue pessoa física/jurídica; total de PF/PJ mantido da baseline")
        estaticos.append("pf.total")

    c_fx = _c(base_pf, "faixa_etaria")
    if c_fx:
        cont = {r: 0 for *_, r in FAIXAS}
        n = 0
        for x in _valido(base_pf[c_fx]):
            g = faixa_para_grupo(x)
            if g:
                cont[g] += 1; n += 1
        pf["idade"] = {"n": n, "d": [[r, cont[r]] for *_, r in FAIXAS]}
    c_gen = _c(base_pf, "genero")
    if c_gen:
        n, lista = _dist(base_pf[c_gen])
        ag = {"Masculino": 0, "Feminino": 0, "Outro": 0}
        for rot, v in lista:
            t = norm_texto(rot)
            ag["Masculino" if t.startswith("masc") else "Feminino" if t.startswith("fem") else "Outro"] += v
        pf["genero"] = {"n": n, "d": [[k, v, *GENERO_ESTILO[k]] for k, v in ag.items() if v]}
    c_uf = _c(base_pf, "uf_manifestante")
    if c_uf:
        v = _valido(base_pf[c_uf]).str.upper().str.slice(0, 2)
        v = v[v.str.fullmatch(r"[A-Z]{2}")]
        pf["uf"] = {"n": len(v), "d": {k: c for k, c in contagem_ordenada(v)}}
    c_raca = _c(base_pf, "raca")
    if c_raca:
        n, lista = _dist(base_pf[c_raca])
        pf["raca"] = {"n": n, "d": [[k, v] for k, v in lista]}
    for chave, nome in (("escolaridade", "escolaridade"), ("profissao", "profissao")):
        col = _c(base_pf, chave)
        if col:
            n, lista = _dist(base_pf[col])
            pf[nome] = {"n": n, "d": [[k, v] for k, v in lista]}
        else:
            avisos.append(f"a base aberta não traz '{chave}'; recorte mantido da baseline"); estaticos.append(f"pf.{chave}")
    c_pj = _c(a, "tipo_pj")
    if not c_pj:
        avisos.append("a base aberta não traz o perfil de pessoa jurídica; recorte mantido da baseline"); estaticos.append("pj")

    # ---- prazo ---------------------------------------------------------------------------
    resp = a[m_resp] if c_sit else a[a["_resp"].notna()]
    if c_atr:
        atr = numero(resp[c_atr]).fillna(0)
        fora_resp = int((atr > 0).sum())
    else:
        fora_resp = int((resp["_resp"] > resp["_prazo"]).sum())
    trat = a[m_trat] if c_sit else a[a["_resp"].isna()]
    fora_trat = int((trat["_prazo"] < data_ref).sum()) if len(trat) else 0
    pct_resp = pct(len(resp) - fora_resp, len(resp), 1) if len(resp) else 100.0
    pct_trat = pct(len(trat) - fora_trat, len(trat), 1) if len(trat) else 100.0
    if fora_resp == 0 and fora_trat == 0:
        nota_prazo = "Nenhuma manifestação respondida ou em tratamento está fora do prazo."
    else:
        nota_prazo = (f"{fora_resp} manifestações respondidas e {fora_trat} em tratamento estão fora do prazo.")

    x = dict(enc=enc, fora_resp=fora_resp, fora_trat=fora_trat, pct_resp=pct_resp, pct_trat=pct_trat,
             data_ref=data_ref, parcial=parcial, ano=ano, ano_ini=ano_ini)
    return d, montar_tokens(d, x), avisos, estaticos


def _milhar(n) -> str:
    return f"{int(n):,}".replace(",", ".")


def _inteiro(v) -> str:  # 100.0 -> "100"
    return str(int(v)) if float(v).is_integer() else fmt_br(v, 1)


def montar_tokens(d: dict, x: dict) -> dict:
    """Textos prontos (totais, datas, percentuais formatados) que o HTML mostra, a partir do DADOS final e de `x`."""
    total = d["total"]
    n_resp, n_arq, n_trat = (d["situacao"][k]["v"] for k in range(3))
    tempo_atual = d["tempo"][-1] if d["tempo"] else 0
    resol_sim = d["resol"][-1] if d.get("resol") else 0
    sat = d["satisfacao"]
    data_ref, ano = x["data_ref"], x["ano"]
    mes_fim = int(data_ref.month)
    if x["fora_resp"] == 0 and x["fora_trat"] == 0:
        nota_prazo = "Nenhuma manifestação respondida ou em tratamento está fora do prazo."
    else:
        nota_prazo = f"{x['fora_resp']} manifestações respondidas e {x['fora_trat']} em tratamento estão fora do prazo."
    return {
        "TOTAL": _milhar(total), "RESPONDIDAS": _milhar(n_resp), "ARQUIVADAS": _milhar(n_arq), "EM_TRAT": _milhar(n_trat),
        "ENCAM": _milhar(x["enc"]), "ENCAM_PCT": fmt_br(pct(x["enc"], total, 1), 1),
        "TEMPO_ATUAL": fmt_br(tempo_atual, 1),
        "PRAZO_RESP_PCT": _inteiro(x["pct_resp"]), "PRAZO_RESP_PCT_N": f"{x['pct_resp']:g}",
        "PRAZO_RESP_FORA": _inteiro(round(100 - x["pct_resp"], 1)),
        "PRAZO_TRAT_PCT": _inteiro(x["pct_trat"]), "PRAZO_TRAT_PCT_N": f"{x['pct_trat']:g}",
        "PRAZO_NOTA": nota_prazo,
        "SAT_MEDIA": fmt_br(sat["media"], 2), "SAT_N": str(sat["respostas"]),
        "RESOL_SIM": _inteiro(round(resol_sim, 1)), "RESOL_NAO": _inteiro(round(100 - resol_sim, 1)),
        "ANO_INI": str(x["ano_ini"]), "ANO_FIM": str(ano),
        "D_RES": fmt_data(data_ref), "D_RES_CURTA": fmt_data(data_ref, True),
        "MES_FIM_ABREV": MESES[mes_fim - 1].lower(), "MES_FIM_NOME": MESES_NOME[mes_fim - 1],
        "MES_FIM_SIT": f"parcial (até {fmt_data(data_ref, True)})" if x["parcial"] else "completo",
        "SOMA_MENSAL": _milhar(sum(d["mensal"]["v"])),
    }


def faixa_para_grupo(rotulo: str) -> str | None:
    """'20 a 29 anos' / '20-39 anos' / 'Até 19 anos' / '80+' -> rótulo do HTML ('20–39 anos', ...)."""
    m = re.search(r"\d+", rotulo or "")
    if not m:
        return None
    ini = int(m.group())
    for lo, hi, rot in FAIXAS:
        if lo <= ini <= hi:
            return rot
    return None
