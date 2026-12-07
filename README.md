# Painel Ouvidoria / LAI — MCom

Extrator que lê os **dados abertos da CGU** (Fala.BR — Manifestações de Ouvidoria e LAI), filtra o Ministério das Comunicações, recalcula os indicadores do **Painel Resolveu?** e do **Painel LAI** e republica o `ouvidoria.html` automaticamente via GitHub Actions + GitHub Pages.

| Pasta / arquivo | Função |
|---|---|
| `src/extrator/` | download, cálculo dos indicadores e geração do HTML |
| `templates/ouvidoria.template.html` | o HTML original com marcadores `{{...}}` e `{{DADOS_JSON}}` / `{{LAI_JSON}}` |
| `config.yaml` | filtro do órgão, URLs de origem, regras de interpretação da situação |
| `data/baseline_*.json` | valores do HTML original; usados só onde a base aberta não traz o dado |
| `docs/` | saída publicada (`index.html` + `data/*.json` + `data/meta.json`) |
| `tools/make_template.py` | gera o template a partir do HTML original (uso único) |

Os avisos de cada execução (o que veio da base aberta e o que ficou na baseline) aparecem no *Summary* do workflow e em `docs/data/meta.json`.
