"""Download dos dados abertos da CGU (com cache local e descoberta de links)."""
from __future__ import annotations

import pathlib
import re
import time
from urllib.parse import urljoin

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; extrator-painel-ouvidoria-mcom/1.0)"}


def baixar(url: str, cache: pathlib.Path | None = None, tentativas: int = 3, timeout: int = 300) -> bytes:
    if cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
    ultimo = None
    for i in range(tentativas):
        try:
            r = requests.get(url, headers=UA, timeout=timeout)
            if r.status_code == 404:
                raise FileNotFoundError(url)
            r.raise_for_status()
            if cache:
                cache.write_bytes(r.content)
            return r.content
        except FileNotFoundError:
            raise
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"falha ao baixar {url}: {ultimo}")


def descobrir_links(pagina: str, padrao: str = r"\.(?:zip|csv)(?:\?|$)") -> list[str]:
    """Lista os links de download (.zip/.csv) encontrados em uma página HTML."""
    html = baixar(pagina).decode("utf-8", errors="ignore")
    achados = re.findall(r'href=["\']([^"\']+)["\']', html, flags=re.I)
    links = [urljoin(pagina, a) for a in achados if re.search(padrao, a, flags=re.I)]
    return list(dict.fromkeys(links))


def url_ouvidoria(cfg: dict) -> str:
    if cfg.get("url"):
        return cfg["url"]
    links = descobrir_links(cfg["pagina"], r"\.zip(?:\?|$)")
    if not links:
        raise RuntimeError("nenhum .zip encontrado na página de dados abertos da Ouvidoria; "
                           "preencha fontes.ouvidoria.url no config.yaml")
    preferidos = [l for l in links if re.search(r"manifest|ouvidoria", l, re.I)]
    return (preferidos or links)[0]
