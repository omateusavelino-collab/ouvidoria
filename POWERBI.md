# Como o extrator lê o Power BI da Central de Painéis

`centralpaineis.cgu.gov.br/visualizar/resolveu` e `/lai` abrem um relatório Power BI dentro de um iframe. O extrator faz o mesmo que o navegador, sem abrir a página:

| # | Chamada | Devolve |
|---|---|---|
| 1 | `GET https://centralpaineis.cgu.gov.br/api/publico/visualizar/{resolveu\|lai}` | `embedUrl` (id do relatório + cluster) e `embedToken` anônimo (~1 h) |
| 2 | `GET <cluster>/explore/reports/<id>/modelsAndExploration` com `Authorization: EmbedToken …` | `modelId`, `datasetId`, `capacityUri` e `mwcToken` |
| 3 | `POST <capacityUri>query` com `Authorization: MWCToken …` | resultado da consulta (formato DSR, decodificado em `dsr.py`) |

As consultas são montadas por `powerbi.py` com os mesmos nomes de tabelas, colunas e medidas do relatório (ex.: `FatManifestacao::Qtd Manifestações`, `Ouvidoria.NomeOuvidoria`). O filtro do MCom é `Ouvidoria.NomeOuvidoria` (Resolveu?) e `0050_dim_ouvidoria.NomOuvidoria` (LAI), resolvido pelo `orgao.regex` do `config.yaml`.

## Ponto que precisa ser confirmado na primeira execução
Os HAR enviados têm os cabeçalhos `Authorization` removidos (o Chrome faz isso ao exportar). Por isso o esquema de autenticação das etapas 2 e 3 vem do comportamento padrão do Power BI embutido (`EmbedToken` / `MWCToken`). O extrator tenta `MWCToken`, depois sem cabeçalho e depois `EmbedToken`, e lembra o que funcionou. O passo **Diagnóstico do Power BI** do workflow mostra qual deu certo. Se todos forem recusados, exporte o HAR de novo com **"Save all as HAR with sensitive data"** e compare o cabeçalho `authorization` da chamada `.../QueryExecutionService/automatic/public/query`.

## Se o painel mudar
- Renomearam uma medida/coluna: o bloco afetado falha sozinho, mantém o valor anterior e aparece em **Avisos** (`docs/data/meta.json` e Summary do workflow). Ajuste o nome em `pbi_resolveu.py` / `pbi_lai.py`. O nome certo está no HAR (aba *Network* → `query` → *Payload*, campo `Property`).
- O Power BI deixou de responder: com `powerbi.usar: auto` o extrator cai para os dados abertos do Fala.BR.

## Segurança
Os HAR contêm tokens anônimos de embed (expiram em ~1 h). Não os publique no repositório.
