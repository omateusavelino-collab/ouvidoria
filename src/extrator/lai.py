"""Calcula o objeto LAI (Painel LAI) a partir de pedidos e recursos já filtrados para o órgão."""
from __future__ import annotations

import copy

import pandas as pd

from .common import achar_coluna, datas, fmt_data, norm_texto, pct

TODO = "Todo o período"
ORDEM_INST = ["1a instancia", "2a instancia", "cgu", "cmri"]


def _col(df, *c):
    col = achar_coluna(df, *c)
    if not col:
        raise RuntimeError(f"coluna {c} não encontrada. Colunas: {list(df.columns)}")
    return col


def _percentuais(serie: pd.Series, top: int | None = None):
    s = serie.dropna().astype("string").str.strip()
    s = s[s != ""]
    if s.empty:
        return []
    vc = s.value_counts()
    tot = int(vc.sum())
    lista = sorted(((str(k), pct(int(v), tot)) for k, v in vc.items()), key=lambda x: (-x[1], x[0]))
    return [[k, v] for k, v in (lista[:top] if top else lista)]


def _inteiro_se_possivel(x: float):
    return int(x) if float(x).is_integer() else round(float(x), 1)


def _bloco(p: pd.DataFrame, r: pd.DataFrame, base: dict, cfg: dict) -> dict:
    """Métricas de um período. `p` = pedidos do período; `r` = recursos cujos pedidos estão no período."""
    ex = cfg["exibicao"]
    out = copy.deepcopy(base) if base else {}
    n = len(p)
    resp = p[p["_resp"].notna()]
    out["rec"], out["resp"] = n, len(resp)
    dias = (resp["_resp"] - resp["_reg"]).dt.days
    out["tempo"] = round(float(dias.mean()), 1) if len(dias) else 0.0
    out["solic"] = int(p["_sol"].nunique()) if "_sol" in p else 0
    com_recurso = int(r["_idped"].nunique()) if len(r) else 0
    out["recurso"] = com_recurso
    out["inicial"] = round(100 - pct(com_recurso, n), 2) if n else 100.0
    out.setdefault("satisf", 0.0)
    out.setdefault("aval", 0)
    out["dec"] = _percentuais(resp["_dec"], ex["top_decisoes_lai"]) if "_dec" in resp else []
    out["ass"] = _percentuais(p["_ass"], ex["top_assuntos_lai"]) if "_ass" in p else []
    # prazo
    if "_prazo" in resp and len(resp):
        fora = int((resp["_resp"] > resp["_prazo"]).sum())
        no_prazo = pct(len(resp) - fora, len(resp), 1)
    else:
        no_prazo = 100.0
    out["no_prazo"] = _inteiro_se_possivel(no_prazo)
    out["fora"] = _inteiro_se_possivel(round(100 - no_prazo, 1))
    # recursos decididos
    dec = r[r["_rresp"].notna() & r["_tipo"].notna()] if len(r) else r
    out["totrec"] = int(len(dec))
    out["recdec"] = _percentuais(dec["_tipo"]) if len(dec) else []
    inst = []
    if len(dec):
        for nome, g in dec.groupby("_inst"):
            t = g["_tipo"].map(norm_texto)
            parcial = t.str.contains("parcialmente").sum()
            reverte = (t.str.contains("deferido") & ~t.str.contains("indeferido|parcialmente")).sum()
            mantem = (t.str.contains("indeferido|nao conhecimento")).sum()
            base_n = int(parcial + reverte + mantem)
            if base_n:
                inst.append([str(nome), int(len(g)), pct(int(mantem), base_n, 2), pct(int(reverte), base_n, 2), pct(int(parcial), base_n, 2)])
            else:
                inst.append([str(nome), int(len(g)), 0, 0, 0])
        inst.sort(key=lambda x: (ORDEM_INST.index(norm_texto(x[0])) if norm_texto(x[0]) in ORDEM_INST else 99, x[0]))
    out["inst"] = inst
    return out


def calcular(pedidos: pd.DataFrame, recursos: pd.DataFrame, cfg: dict, baseline: dict, hoje=None, ano_minimo_fim: int | None = None):
    avisos, estaticos = [], []
    p = pedidos.copy()
    p["_reg"] = datas(p[_col(p, "dataregistro", "data_registro")])
    p = p[p["_reg"].notna()]
    if p.empty:
        raise RuntimeError("nenhum pedido LAI com data de registro válida para o órgão informado")
    p["_resp"] = datas(p[_col(p, "dataresposta", "data_resposta")])
    c_prazo = achar_coluna(p, "prazoatendimento", "prazo_atendimento")
    if c_prazo:
        p["_prazo"] = datas(p[c_prazo])
    c = achar_coluna(p, "idsolicitante", "id_solicitante"); p["_sol"] = p[c] if c else p.index
    c = achar_coluna(p, "decisao"); p["_dec"] = p[c] if c else None
    c = achar_coluna(p, "assuntopedido", "assunto_pedido", "assunto"); p["_ass"] = p[c] if c else None
    c = achar_coluna(p, "idpedido", "id_pedido"); p["_id"] = p[c] if c else p.index
    p["_ano"] = p["_reg"].dt.year

    r = recursos.copy()
    if len(r):
        r["_idped"] = r[_col(r, "idpedido", "id_pedido")]
        r["_rresp"] = datas(r[_col(r, "dataresposta", "data_resposta")])
        r["_tipo"] = r[_col(r, "tiporesposta", "tipo_resposta")].astype("string").str.strip().replace("", pd.NA)
        c = achar_coluna(r, "instancia"); r["_inst"] = r[c] if c else "Não informada"
        ano_por_pedido = p.drop_duplicates("_id").set_index("_id")["_ano"]
        r["_ano"] = r["_idped"].map(ano_por_pedido)
        r = r[r["_ano"].notna()]
    else:
        for col in ("_idped", "_rresp", "_tipo", "_inst", "_ano"):
            r[col] = pd.Series(dtype="object")

    data_ref = min(max(p["_reg"].max(), p["_resp"].max() if p["_resp"].notna().any() else p["_reg"].max()),
                   pd.Timestamp(hoje or pd.Timestamp.now()).normalize())
    ano_fim = max(int(data_ref.year), int(ano_minimo_fim or 0))
    ano_ini = int(cfg["exibicao"]["ano_inicial"])
    anos = list(range(ano_ini, ano_fim + 1))
    desde = int(p["_ano"].min())

    out = {}
    for y in anos:
        py, ry = p[p["_ano"] == y], r[r["_ano"] == y]
        out[str(y)] = _bloco(py, ry, baseline.get(str(y)), cfg)
    out[TODO] = _bloco(p, r, baseline.get(TODO), cfg)

    if not cfg["fontes"]["lai"].get("pesquisa_satisfacao_url"):
        avisos.append("satisfação do usuário (LAI) não faz parte dos CSVs de pedidos/recursos; "
                      "mantida da baseline (configure fontes.lai.pesquisa_satisfacao_url se houver base)")
        estaticos.append("lai.satisf/aval")

    um = [y for y in anos if out[str(y)].get("aval") == 1]
    nota = f" · {um[0]} tem apenas 1 avaliação" if len(um) == 1 else ""
    tokens = {
        "D_LAI": fmt_data(data_ref), "D_LAI_CURTA": fmt_data(data_ref, True),
        "LAI_INICIO": fmt_data(p["_reg"].min()), "LAI_DESDE": str(desde),
        "SAT_LAI_NOTA": nota, "LAI_ANOS_JSON": [str(y) for y in anos],
    }
    return out, tokens, avisos, estaticos
