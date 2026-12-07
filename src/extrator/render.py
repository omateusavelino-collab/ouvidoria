"""Preenche o template HTML com os dados calculados."""
from __future__ import annotations

import json
import re


def js(obj) -> str:
    """JSON seguro para embutir em <script> (valido como literal JS)."""
    return (json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def renderizar(template: str, tokens: dict) -> str:
    def troca(m):
        k = m.group(1)
        if k not in tokens:
            raise KeyError(f"token sem valor: {k}")
        v = tokens[k]
        return v if isinstance(v, str) else js(v)
    return re.sub(r"\{\{(\w+)\}\}", troca, template)
