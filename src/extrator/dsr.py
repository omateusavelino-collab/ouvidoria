"""Decodificador do formato 'DSR' (DataShape Result) devolvido pelo Power BI em /query.

Cada linha traz `C` (valores em ordem), `R` (máscara de bits: coluna repete o valor da linha anterior) e `Ø`
(máscara de bits: coluna nula). Quando a linha tem uma única coluna, o valor pode vir direto na chave da coluna
(`{"M0": 123}`), e colunas com dicionário (`DN`) trazem índice em `ValueDicts`.
Só decodifica o agrupamento primário; as consultas do extrator são montadas de forma "achatada" para isso bastar.
"""
from __future__ import annotations

import datetime as dt


def _converte(v, tipo):
    if tipo == 7 and isinstance(v, (int, float)):          # data: ms desde 1970
        return dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=v)
    return v


def decodificar(data: dict) -> tuple[list[str], list[list]]:
    """`data` = response['results'][i]['result']['data']. Devolve (nomes_das_colunas, linhas)."""
    nomes = [(s or {}).get("Name") for s in data.get("descriptor", {}).get("Select", [])]
    ds = data["dsr"]["DS"][0]
    dicts = ds.get("ValueDicts", {})
    linhas: list[list] = []
    for ph in ds.get("PH", []):
        for dm in ph.values():
            esquema, anterior = None, []
            for row in dm:
                if "S" in row:
                    esquema = row["S"]
                if esquema is None:
                    raise ValueError("linha sem esquema (S)")
                mask_r, mask_n = row.get("R", 0), row.get("Ø", 0)
                it = iter(row.get("C", []))
                atual = []
                for j, col in enumerate(esquema):
                    bit = 1 << j
                    if mask_n & bit:
                        v = None
                    elif mask_r & bit:
                        v = anterior[j] if j < len(anterior) else None
                    else:
                        if col["N"] in row:
                            v = row[col["N"]]
                        else:
                            v = next(it, None)
                        if "DN" in col and isinstance(v, int) and col["DN"] in dicts:
                            v = dicts[col["DN"]][v]
                        v = _converte(v, col.get("T"))
                    atual.append(v)
                linhas.append(atual)
                anterior = atual
    largura = max((len(l) for l in linhas), default=len(nomes))
    nomes = [n or f"col{i}" for i, n in enumerate(nomes)]
    nomes = (nomes + [f"col{i}" for i in range(len(nomes), largura)])[:max(largura, len(nomes))]
    return nomes, linhas
