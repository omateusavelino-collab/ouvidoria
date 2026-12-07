# Extrator de dados — Painéis Ouvidoria / LAI (MCom)

Lê o Power BI da Central de Painéis da CGU (com os dados abertos do Fala.BR como reserva), filtra o Ministério das Comunicações e grava **somente JSON** em `dados/`. Este repositório não contém nem publica HTML.

| Arquivo | Conteúdo |
|---|---|
| `dados/painel.json` | tudo que o HTML precisa: `ouvidoria`, `lai`, `lai_anos`, `textos` (totais e datas já formatados) e `meta` |
| `dados/ouvidoria.json` | objeto `DADOS` (Resolveu?) |
| `dados/lai.json` | objeto `LAI` (Painel LAI) |
| `dados/meta.json` | fonte usada, datas de referência e avisos da execução |

| Pasta | Função |
|---|---|
| `src/extrator/` | cliente do Power BI (`powerbi.py`, `dsr.py`), mapeamentos (`pbi_resolveu.py`, `pbi_lai.py`), reserva por dados abertos (`ouvidoria.py`, `lai.py`) e `cli.py` |
| `baseline/` | últimos valores conhecidos; usados só onde a fonte não traz o dado |
| `config.yaml` | filtro do órgão, fonte (`powerbi.usar`) e regras |
| `.github/workflows/atualizar.yml` | execução diária e gravação dos JSON |

Detalhes do acesso ao Power BI em [POWERBI.md](POWERBI.md).
