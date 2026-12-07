# Painel Ouvidoria / LAI — MCom

Extrator que lê os **dados abertos da CGU** (Fala.BR — Manifestações de Ouvidoria e LAI), filtra o Ministério das Comunicações, recalcula os indicadores do **Painel Resolveu?** e do **Painel LAI** e republica o `ouvidoria.html` automaticamente via GitHub Actions + GitHub Pages.

| Pasta / arquivo | Função |
|---|---|
| `src/extrator/` | `powerbi.py`/`dsr.py` (cliente Power BI), `pbi_resolveu.py`/`pbi_lai.py` (mapeamento), `ouvidoria.py`/`lai.py` (dados abertos), `render.py`, `cli.py` |
| `templates/ouvidoria.template.html` | o HTML original com marcadores `{{...}}` e `{{DADOS_JSON}}` / `{{LAI_JSON}}` |
| `config.yaml` | filtro do órgão, URLs de origem, regras de interpretação da situação |
| `data/baseline_*.json` | valores do HTML original; usados só onde a base aberta não traz o dado |
| `docs/` | saída publicada (`index.html` + `data/*.json` + `data/meta.json`) |
| `tools/make_template.py` | gera o template a partir do HTML original (uso único) |

**Fonte dos dados:** por padrão o extrator lê o **Power BI da Central de Painéis** (mesmos números do painel) e, se ele falhar, cai para os **dados abertos do Fala.BR**. Detalhes e ponto de atenção sobre autenticação em [POWERBI.md](POWERBI.md). Teste local: `PYTHONPATH=src python -m extrator.diagnostico`.

Os avisos de cada execução (o que veio da base aberta e o que ficou na baseline) aparecem no *Summary* do workflow e em `docs/data/meta.json`.
