"""Utilitários compartilhados: normalização de colunas, leitura de CSV, datas, filtro de órgão."""
from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from typing import Iterable

import pandas as pd


def norm(texto) -> str:
    """minúsculo, sem acento, só [a-z0-9_]."""
    if texto is None or (isinstance(texto, float) and pd.isna(texto)):
        return ""
    t = unicodedata.normalize("NFKD", str(texto))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def norm_texto(texto) -> str:
    """minúsculo, sem acento, mantém espaços (para busca por substring/regex)."""
    return norm(texto).replace("_", " ")


def achar_coluna(df: pd.DataFrame, *candidatas: str) -> str | None:
    """Primeira coluna cujo nome normalizado bate com algum candidato (exato, depois por substring)."""
    cols = list(df.columns)
    for c in candidatas:
        if c in cols:
            return c
    for c in candidatas:
        for col in cols:
            if c in col:
                return col
    return None


def _ler_blocos(raw: bytes, encoding: str, sep: str, chunksize: int):
    return pd.read_csv(io.BytesIO(raw), sep=sep, encoding=encoding, dtype=str, chunksize=chunksize,
                       on_bad_lines="skip", engine="python" if sep not in (";", ",", "\t") else "c",
                       keep_default_na=False, na_values=[""])


def ler_csv_filtrado(raw: bytes, coluna_orgao: Iterable[str], regex_orgao: str | None, chunksize: int = 200_000) -> pd.DataFrame:
    """Lê um CSV do Fala.BR em blocos e já filtra pelo órgão (economiza memória)."""
    ultimo_erro = None
    for enc in (("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ()) + ("utf-8-sig", "latin-1"):
        for sep in (";", "\t", ","):
            try:
                partes = []
                for bloco in _ler_blocos(raw, enc, sep, chunksize):
                    if bloco.shape[1] < 3:
                        raise ValueError("separador incorreto")
                    bloco.columns = [norm(c) for c in bloco.columns]
                    if regex_orgao:
                        col = achar_coluna(bloco, *coluna_orgao)
                        if col is None:
                            raise KeyError(f"coluna de órgão não encontrada; colunas: {list(bloco.columns)}")
                        mascara = bloco[col].fillna("").map(norm_texto).str.contains(regex_orgao, regex=True)
                        bloco = bloco[mascara]
                    partes.append(bloco)
                if partes:
                    return pd.concat(partes, ignore_index=True)
            except (UnicodeDecodeError, ValueError, pd.errors.ParserError) as e:
                ultimo_erro = e
                continue
    raise RuntimeError(f"não consegui ler o CSV ({ultimo_erro})")


def csvs_do_zip(raw: bytes):
    """Gera (nome, bytes) de cada .csv dentro do zip. Se não for zip, devolve o próprio conteúdo."""
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            for nome in z.namelist():
                if nome.lower().endswith(".csv"):
                    yield nome, z.read(nome)
    else:
        yield "arquivo.csv", raw


def datas(serie: pd.Series) -> pd.Series:
    """Converte dd/mm/aaaa (com ou sem hora) ou aaaa-mm-dd para datetime."""
    s = serie.astype("string").str.strip().str.slice(0, 10)
    d = pd.to_datetime(s, format="%d/%m/%Y", errors="coerce")
    if d.notna().sum() < s.notna().sum() * 0.5:
        d2 = pd.to_datetime(s, format="%Y-%m-%d", errors="coerce")
        d = d.fillna(d2)
    return d


def numero(serie: pd.Series) -> pd.Series:
    return pd.to_numeric(serie.astype("string").str.replace(",", ".", regex=False), errors="coerce")


def pct(parte: float, total: float, casas: int = 2) -> float:
    return round(100.0 * parte / total, casas) if total else 0.0


def fmt_br(valor: float, casas: int = 1) -> str:
    return f"{valor:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_data(d, curta: bool = False) -> str:
    return d.strftime("%d/%m" if curta else "%d/%m/%Y")


MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
MESES_NOME = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
              "setembro", "outubro", "novembro", "dezembro"]


def contagem_ordenada(serie: pd.Series, vazio: str | None = None) -> list[tuple[str, int]]:
    """Contagem decrescente (desempate alfabético). Valores vazios viram `vazio` (ou são descartados)."""
    s = serie.astype("string").str.strip()
    s = s.where(s != "", None)
    if vazio is not None:
        s = s.fillna(vazio)
    else:
        s = s.dropna()
    vc = s.value_counts()
    return sorted(((str(k), int(v)) for k, v in vc.items()), key=lambda x: (-x[1], x[0]))
