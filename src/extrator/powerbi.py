"""Cliente do Power BI embutido na Central de Painéis da CGU (acesso público/anônimo).

Fluxo (o mesmo que o navegador faz ao abrir centralpaineis.cgu.gov.br/visualizar/<painel>):
  1. GET  /api/publico/visualizar/<painel>      -> embedUrl + embedToken (anônimo, ~1h)
  2. GET  <cluster>/explore/reports/<id>/modelsAndExploration
                                                 -> modelId, datasetId, capacityUri e mwcToken
  3. POST <capacityUri>query                     -> consultas semânticas (DAX) e resultado em DSR

Aqui montamos nossas próprias consultas (tabela.coluna / tabela::medida + filtros) em vez de ler imagens do painel.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import re
import uuid
from urllib.parse import parse_qs, urlparse

import pandas as pd
import requests

from .dsr import decodificar

BASE_CENTRAL = "https://centralpaineis.cgu.gov.br"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/158.0 Safari/537.36")


class PowerBIErro(RuntimeError):
    pass


# --------------------------------------------------------------------------- literais e filtros
def lit(v) -> dict:
    """Valor Python -> literal do Power BI."""
    if v is None:
        return {"Literal": {"Value": "null"}}
    if isinstance(v, bool):
        return {"Literal": {"Value": "true" if v else "false"}}
    if isinstance(v, int):
        return {"Literal": {"Value": f"{v}L"}}
    if isinstance(v, float):
        return {"Literal": {"Value": f"{v}D"}}
    if isinstance(v, (dt.datetime, dt.date, pd.Timestamp)):
        d = pd.Timestamp(v)
        return {"Literal": {"Value": f"datetime'{d:%Y-%m-%dT%H:%M:%S}'"}}
    return {"Literal": {"Value": "'" + str(v).replace("'", "''") + "'"}}


def _sep(spec: str) -> tuple[str, str, bool]:
    """'Tabela.Coluna' -> (tabela, coluna, False) · 'Tabela::Medida' -> (tabela, medida, True)."""
    if "::" in spec:
        t, p = spec.split("::", 1)
        return t, p, True
    t, p = spec.split(".", 1)
    return t, p, False


AGREGACOES = {"sum": 0, "avg": 1, "count": 2, "min": 3, "max": 4, "countnonnull": 5}


class Consulta:
    """Monta uma consulta semântica 'achatada' (um único agrupamento primário)."""

    def __init__(self, selecionar: list[str], filtros: list[tuple] | None = None, limite: int = 30000):
        self.sel, self.filtros, self.limite = selecionar, filtros or [], limite
        self._alias: dict[str, str] = {}

    def _a(self, entidade: str) -> str:
        if entidade not in self._alias:
            self._alias[entidade] = f"t{len(self._alias)}"
        return self._alias[entidade]

    def _ref(self, spec: str) -> dict:
        t, p, medida = _sep(spec)
        chave = "Measure" if medida else "Column"
        return {chave: {"Expression": {"SourceRef": {"Source": self._a(t)}}, "Property": p}}

    def _select(self, spec: str) -> dict:
        m = re.match(r"^(sum|avg|count|min|max|countnonnull):(.+)$", spec)
        if m:
            return {"Aggregation": {"Expression": self._ref(m.group(2)), "Function": AGREGACOES[m.group(1)]}, "Name": spec}
        d = self._ref(spec)
        d["Name"] = spec
        return d

    def _cond(self, f: tuple) -> dict:
        op, spec, *args = f
        col = self._ref(spec)
        if op == "in":
            return {"Condition": {"In": {"Expressions": [col], "Values": [[lit(v)] for v in args[0]]}}}
        if op in ("ge", "gt", "le", "lt", "eq"):
            kind = {"eq": 0, "gt": 1, "ge": 2, "lt": 3, "le": 4}[op]
            return {"Condition": {"Comparison": {"ComparisonKind": kind, "Left": col, "Right": lit(args[0])}}}
        if op == "notnull":
            return {"Condition": {"Not": {"Expression": {"Comparison": {"ComparisonKind": 0, "Left": col, "Right": lit(None)}}}}}
        if op == "contains":
            return {"Condition": {"Contains": {"Left": col, "Right": lit(args[0])}}}
        raise ValueError(op)

    def comando(self) -> dict:
        sel = [self._select(s) for s in self.sel]
        where = [self._cond(f) for f in self.filtros]
        frm = [{"Name": a, "Entity": e, "Type": 0} for e, a in self._alias.items()]
        return {"SemanticQueryDataShapeCommand": {
            "Query": {"Version": 2, "From": frm, "Select": sel, "Where": where},
            "Binding": {"Primary": {"Groupings": [{"Projections": list(range(len(sel)))}]},
                        "DataReduction": {"DataVolume": 4, "Primary": {"Window": {"Count": self.limite}}},
                        "Version": 1},
            "ExecutionMetricsKind": 1}}


def vazio(x) -> bool:
    """None, NaN, NaT ou pd.NA (o pandas troca None por NaN conforme a versão)."""
    try:
        return x is None or bool(pd.isna(x))
    except (TypeError, ValueError):
        return False


def quadro(linhas: list[list], colunas: list[str]) -> pd.DataFrame:
    """DataFrame de objetos, com nulos sempre como None (independe da versão do pandas)."""
    n = max((len(l) for l in linhas), default=len(colunas))
    cols = (list(colunas) + [f"col{i}" for i in range(len(colunas), n)])[:n]
    df = pd.DataFrame(linhas, columns=cols, dtype=object) if linhas else pd.DataFrame(columns=colunas, dtype=object)
    return df.astype(object).where(df.notna(), None)


# --------------------------------------------------------------------------- cliente
class PainelPublico:
    def __init__(self, slug: str, base: str = BASE_CENTRAL, sessao: requests.Session | None = None, timeout: int = 90):
        self.slug, self.base, self.timeout = slug, base.rstrip("/"), timeout
        self.s = sessao or requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"})
        self.report_id = self.dataset_id = self.model_id = self.capacity_uri = self.mwc = self.embed_token = None
        self.visual_id = None
        self._auth_ok: str | None = None

    # -- 1 e 2
    def conectar(self) -> "PainelPublico":
        r = self.s.get(f"{self.base}/api/publico/visualizar/{self.slug}", timeout=self.timeout,
                       headers={"Accept": "application/json", "Referer": f"{self.base}/visualizar/{self.slug}"})
        r.raise_for_status()
        j = r.json()
        emb = j["embedReports"][0]
        self.embed_token = j["embedToken"]
        qs = parse_qs(urlparse(emb["embedUrl"]).query)
        self.report_id = qs["reportId"][0]
        cfg = qs.get("config", [""])[0]
        cfg = json.loads(base64.urlsafe_b64decode(cfg + "=" * (-len(cfg) % 4))) if cfg else {}
        cluster = (cfg.get("clusterUrl") or "https://api.powerbi.com").rstrip("/")
        url = f"{cluster}/explore/reports/{self.report_id}/modelsAndExploration?preferReadOnlySession=true&skipQueryData=true"
        h = {"Accept": "application/json", "Authorization": f"EmbedToken {self.embed_token}", "Origin": "https://app.powerbi.com",
             "Referer": "https://app.powerbi.com/", "X-PowerBI-HostEnv": "Embed for Customers",
             "ActivityId": str(uuid.uuid4()), "RequestId": str(uuid.uuid4())}
        r = self.s.get(url, headers=h, timeout=self.timeout)
        if r.status_code >= 400:
            raise PowerBIErro(f"modelsAndExploration -> HTTP {r.status_code}: {r.text[:200]}")
        d = r.json()
        m = d["models"][0]
        self.model_id, self.dataset_id = m["id"], m["dbName"]
        ex = d["exploration"]
        self.capacity_uri, self.mwc = ex["capacityUri"], ex["mwcToken"]
        for sec in ex.get("sections", []):
            for vc in sec.get("visualContainers", []):
                self.visual_id = vc.get("objectName")
                break
            if self.visual_id:
                break
        return self

    # -- 3
    def _headers(self, esquema: str) -> dict:
        h = {"Content-Type": "application/json;charset=UTF-8", "Accept": "application/json, text/plain, */*",
             "Origin": "https://app.powerbi.com", "Referer": "https://app.powerbi.com/",
             "X-Ms-Workload-Resource-Moniker": self.dataset_id,
             "ActivityId": str(uuid.uuid4()), "RequestId": str(uuid.uuid4())}
        if esquema == "mwc":
            h["Authorization"] = f"MWCToken {self.mwc}"
        elif esquema == "embed":
            h["Authorization"] = f"EmbedToken {self.embed_token}"
        return h                                                   # "none" = sem Authorization

    def _post(self, corpo: dict) -> dict:
        url = self.capacity_uri.rstrip("/") + "/query"
        ordem = [self._auth_ok] if self._auth_ok else ["mwc", "none", "embed"]
        ultimo = None
        for esq in ordem:
            r = self.s.post(url, headers=self._headers(esq), data=json.dumps(corpo, ensure_ascii=False).encode("utf-8"),
                            timeout=self.timeout)
            if r.status_code in (401, 403):
                ultimo = f"HTTP {r.status_code} com autenticação '{esq}'"
                continue
            if r.status_code >= 400:
                raise PowerBIErro(f"query -> HTTP {r.status_code}: {r.text[:300]}")
            self._auth_ok = esq
            return r.json()
        raise PowerBIErro(f"query recusada ({ultimo}). Veja POWERBI.md (autenticação).")

    def consultar(self, selecionar: list[str], filtros: list[tuple] | None = None, limite: int = 30000) -> pd.DataFrame:
        c = Consulta(selecionar, filtros, limite)
        corpo = {"version": "1.0.0",
                 "queries": [{"Query": {"Commands": [c.comando()]}, "QueryId": "",
                              "ApplicationContext": {"DatasetId": self.dataset_id,
                                                     "Sources": [{"ReportId": self.report_id, "VisualId": self.visual_id or ""}]}}],
                 "cancelQueries": [], "modelId": self.model_id, "userPreferredLocale": "pt-BR", "allowLongRunningQueries": True}
        resp = self._post(corpo)
        res = resp["results"][0]
        if "error" in res or "result" not in res:
            raise PowerBIErro(f"consulta {selecionar}: {json.dumps(res, ensure_ascii=False)[:400]}")
        data = res["result"]["data"]
        if "dsr" in data and data["dsr"].get("DS", [{}])[0].get("DataShapeId") is None and \
                "error" in json.dumps(data["dsr"])[:200].lower():
            raise PowerBIErro(f"consulta {selecionar}: {json.dumps(data['dsr'], ensure_ascii=False)[:300]}")
        _, linhas = decodificar(data)
        return quadro(linhas, selecionar)
