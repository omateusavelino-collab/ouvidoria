"""Diagnóstico do acesso ao Power BI: mostra cada etapa e onde parou. Uso: python -m extrator.diagnostico"""
from __future__ import annotations

import os
import pathlib
import sys

import yaml

from .common import norm_texto
from .powerbi import PainelPublico, PowerBIErro

RAIZ = pathlib.Path(__file__).resolve().parents[2]


def main() -> int:
    cfg = yaml.safe_load((RAIZ / "config.yaml").read_text(encoding="utf8"))
    linhas, ok_geral = ["## Diagnóstico do Power BI", ""], True

    def log(txt):
        print(txt)
        linhas.append(txt)

    for nome, entidade_org, coluna_org, medida in (
            ("resolveu", "Ouvidoria", "NomeOuvidoria", "FatManifestacao::Qtd Manifestações"),
            ("lai", "0050_dim_ouvidoria", "NomOuvidoria", "Medidas::pedidos_qtd")):
        try:
            p = PainelPublico(cfg["powerbi"][nome]["slug"]).conectar()
            log(f"- **{nome}** · conexão ok · relatório `{p.report_id}` · modelo `{p.model_id}` · capacidade `{p.capacity_uri.split('/')[2].split('.')[0]}…`")
            total = p.consultar([medida]).iloc[0, 0]
            log(f"  - consulta ok (autenticação **{p._auth_ok}**) · {medida} nacional = {total}")
            nomes = p.consultar([f"{entidade_org}.{coluna_org}"]).iloc[:, 0].dropna().unique()
            casados = [n for n in nomes if __import__("re").search(cfg["orgao"]["regex"], norm_texto(n))]
            log(f"  - órgãos no painel: {len(nomes)} · casam com orgao.regex: {casados}")
            ok_geral &= bool(casados)
        except (PowerBIErro, Exception) as e:  # noqa: BLE001
            ok_geral = False
            log(f"- **{nome}** · FALHOU: `{str(e)[:300]}`")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf8") as f:
            f.write("\n".join(linhas) + "\n")
    return 0 if ok_geral else 1


if __name__ == "__main__":
    sys.exit(main())
