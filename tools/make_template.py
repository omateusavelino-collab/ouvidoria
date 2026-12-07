#!/usr/bin/env python
"""Converte o ouvidoria.html original em templates/ouvidoria.template.html.

Troca os números/datas fixos por marcadores {{TOKEN}} e os objetos JS DADOS e LAI
por {{DADOS_JSON}} e {{LAI_JSON}}. Rodar uma única vez (o template já vem commitado).
"""
import re, sys, pathlib

raiz = pathlib.Path(__file__).resolve().parents[1]
h = (raiz / "tools" / "ouvidoria_original.html").read_text(encoding="utf8")

def sub1(pat, rep, texto, flags=0, minimo=1):
    novo, n = re.subn(pat, rep, texto, flags=flags)
    if n < minimo:
        sys.exit(f"padrão sem ocorrência: {pat}")
    return novo

# 1) objetos de dados no JS -------------------------------------------------
h = sub1(r"const DADOS = \{.*?\n  \};\n  const UF_NOME", "const DADOS = {{DADOS_JSON}};\n  const UF_NOME", h, re.S)
h = sub1(r"const LAI = \{.*?\};\n  const LAI_ANOS = \[[^\]]*\]", "const LAI = {{LAI_JSON}};\n  const LAI_ANOS = {{LAI_ANOS_JSON}}", h, re.S)
h = sub1(r"// ---------- DADOS \(fonte:[^\n]*", "// ---------- DADOS (fonte: Painel Resolveu? — CGU · MCOM · gerado por extrator em {{GERADO_EM}}) ----------", h)
h = sub1(r"// ---------- LAI \(fonte:[^\n]*", "// ---------- LAI (fonte: Painel LAI — CGU · MCOM · gerado por extrator em {{GERADO_EM}}) ----------", h)

# 2) JS: textos com data/ano ---------------------------------------------------
h = h.replace("(LAI_PER === '2026' ? 'em 2026 (até 09/11)' : 'em ' + LAI_PER)",
              "(LAI_PER === '{{ANO_FIM}}' ? 'em {{ANO_FIM}} (até {{D_LAI_CURTA}})' : 'em ' + LAI_PER)")
h = h.replace("LAI_ANOS.map((y) => y === '2026' ? '2026*' : y)",
              "LAI_ANOS.map((y) => y === '{{ANO_FIM}}' ? '{{ANO_FIM}}*' : y)")
h = h.replace("'Manifestações registradas por mês em 2026'", "'Manifestações registradas por mês em {{ANO_FIM}}'")
h = h.replace("' do total registrado em 2026.'", "' do total registrado em {{ANO_FIM}}.'")
h = h.replace("' (até 10/11/2026) · faixa etária até 10/11/2026; gênero, localização, raça/cor, escolaridade e profissão até 13/10/2026 · os percentuais",
              "' (até {{D_RES}}) · os percentuais")
# texto do insight de tipos usa 379+329 fixos -> usa os dois maiores tipos reais
h = h.replace("fmtN(379 + 329)", "fmtN(DADOS.tipos[0].v + DADOS.tipos[1].v)")
h = h.replace("fmtP((379 + 329) / DADOS.total * 100)", "fmtP((DADOS.tipos[0].v + DADOS.tipos[1].v) / DADOS.total * 100)")
h = h.replace("'<b>Solicitações</b> e <b>denúncias</b> somam '", "'<b>' + DADOS.tipos[0].l + '</b> e <b>' + DADOS.tipos[1].l + '</b> somam '")
h = h.replace(" Não houve pedidos de simplificação no período.'", "'")

h = h.replace("[['Respondidos no prazo', d.no_prazo + '%'], ['Respondidos fora do prazo', d.fora + '%']]",
              "[['Respondidos no prazo', fmtD(d.no_prazo, d.no_prazo % 1 ? 1 : 0) + '%'], ['Respondidos fora do prazo', fmtD(d.fora, d.fora % 1 ? 1 : 0) + '%']]")

# 3) marcação (HTML) -----------------------------------------------------------
tr = [
 (r"Grandes Números · cadastros de 01/01/2026 a 10/11/2026", "Grandes Números · cadastros de 01/01/{{ANO_FIM}} a {{D_RES}}"),
 (r"Cadastros de 01/01/2026 a (?:10/11|13/10)/2026", "Cadastros de 01/01/{{ANO_FIM}} a {{D_RES}}"),
 (r"Total e faixa etária até 10/11/2026 · demais recortes até 13/10/2026", "Dados até {{D_RES}}"),
 (r"70 respostas à pesquisa · cadastros até 10/11/2026", "{{SAT_N}} respostas à pesquisa · cadastros até {{D_RES}}"),
 (r"Distribuição das 70 respostas", "Distribuição das {{SAT_N}} respostas"),
 (r"Jan a out/2026 · 819 manifestações · outubro parcial \(até 13/10\)",
  "Jan a {{MES_FIM_ABREV}}/{{ANO_FIM}} · {{SOMA_MENSAL}} manifestações · {{MES_FIM_NOME}} {{MES_FIM_SIT}}"),
 (r"2020 a 2026 · 2026 parcial \(até 10/11\)", "{{ANO_INI}} a {{ANO_FIM}} · {{ANO_FIM}} parcial (até {{D_RES_CURTA}})"),
 (r"2020 a 2026 · 2026 parcial \(até 09/11\) · de 2012 a 2019 não há pedidos", "{{ANO_INI}} a {{ANO_FIM}} · {{ANO_FIM}} parcial (até {{D_LAI_CURTA}})"),
 (r" · 2020 tem apenas 1 avaliação", "{{SAT_LAI_NOTA}}"),
 (r"2020 a 2026", "{{ANO_INI}} a {{ANO_FIM}}"),
 (r"pedidos de 15/05/2012 a 09/11/2026", "pedidos de {{LAI_INICIO}} a {{D_LAI}}"),
 (r"15/05/2012 a 09/11/2026", "{{LAI_INICIO}} a {{D_LAI}}"),
 (r"cadastros de 01/01/2026 a 10/11/2026 \(série mensal, assuntos/subassuntos e parte do perfil até 13/10/2026\)",
  "cadastros de 01/01/{{ANO_FIM}} a {{D_RES}}"),
 (r">912 manifestações<", ">{{TOTAL}} manifestações<"),
 (r">912 registradas ·", ">{{TOTAL}} registradas ·"),
 (r"Encaminhadas a outros órgãos \(522\)", "Encaminhadas a outros órgãos ({{ENCAM}})"),
 (r"Respondidas · 687", "Respondidas · {{RESPONDIDAS}}"),
 (r"Em tratamento · 74", "Em tratamento · {{EM_TRAT}}"),
 (r"Nenhuma manifestação respondida ou em tratamento está fora do prazo\.", "{{PRAZO_NOTA}}"),
 (r"<b>17,5</b>", "<b>{{TEMPO_ATUAL}}</b>"),
 (r"<b>100% no prazo</b></div><div class=\"ov-bar\"><i style=\"width:100%\"></i></div></div>\s*<div class=\"ov-prazo-row\">",
  "<b>{{PRAZO_RESP_PCT}}% no prazo</b></div><div class=\"ov-bar\"><i style=\"width:{{PRAZO_RESP_PCT_N}}%\"></i></div></div>\n                  <div class=\"ov-prazo-row\">"),
 (r"<b>100% no prazo</b></div><div class=\"ov-bar\"><i style=\"width:100%\"></i></div></div>\s*</div>\s*</div>\s*<p class=\"as-source\">\{\{PRAZO_NOTA\}\}",
  "<b>{{PRAZO_TRAT_PCT}}% no prazo</b></div><div class=\"ov-bar\"><i style=\"width:{{PRAZO_TRAT_PCT_N}}%\"></i></div></div>\n                </div>\n              </div>\n              <p class=\"as-source\">{{PRAZO_NOTA}}"),
 (r"<b>100%</b><span>Sim, resolvida</span>", "<b>{{RESOL_SIM}}%</b><span>Sim, resolvida</span>"),
 (r"<b>0%</b><span>Não resolvida</span>", "<b>{{RESOL_NAO}}%</b><span>Não resolvida</span>"),
]
for pat, rep in tr:
    h = sub1(pat, rep, h)

# Grandes números (primeiro bloco <dl>)
dl_ini = h.index('id="ovSecNumeros"'); dl_fim = h.index("</dl>", dl_ini)
bloco = h[dl_ini:dl_fim]
for pat, rep in [
 (r'program-metric-value">912<span class="program-metric-unit">em 2026<', 'program-metric-value">{{TOTAL}}<span class="program-metric-unit">em {{ANO_FIM}}<'),
 (r'>Respondidas</span><span class="pm-bd-value">687<', '>Respondidas</span><span class="pm-bd-value">{{RESPONDIDAS}}<'),
 (r'>Arquivadas</span><span class="pm-bd-value">151<', '>Arquivadas</span><span class="pm-bd-value">{{ARQUIVADAS}}<'),
 (r'>Em tratamento</span><span class="pm-bd-value">74<', '>Em tratamento</span><span class="pm-bd-value">{{EM_TRAT}}<'),
 (r'program-metric-value">17,5<', 'program-metric-value">{{TEMPO_ATUAL}}<'),
 (r'>Respondidas no prazo</span><span class="pm-bd-value">100%<', '>Respondidas no prazo</span><span class="pm-bd-value">{{PRAZO_RESP_PCT}}%<'),
 (r'>Respondidas fora do prazo</span><span class="pm-bd-value">0%<', '>Respondidas fora do prazo</span><span class="pm-bd-value">{{PRAZO_RESP_FORA}}%<'),
 (r'program-metric-value">522<', 'program-metric-value">{{ENCAM}}<'),
 (r'>57,2%<', '>{{ENCAM_PCT}}%<'),
 (r'program-metric-value">67,86%<', 'program-metric-value">{{SAT_MEDIA}}%<'),
 (r'>Respostas à pesquisa</span><span class="pm-bd-value">70<', '>Respostas à pesquisa</span><span class="pm-bd-value">{{SAT_N}}<'),
 (r'>Resolutividade</span><span class="pm-bd-value">100%<', '>Resolutividade</span><span class="pm-bd-value">{{RESOL_SIM}}%<'),
]:
    bloco = sub1(pat, rep, bloco)
h = h[:dl_ini] + bloco + h[dl_fim:]

# 4) datas de referência restantes ------------------------------------------
h = h.replace("'desde 2012'", "'desde {{LAI_DESDE}}'")
h = h.replace("09/11/2026", "{{D_LAI}}")
h = h.replace("10/11/2026", "{{D_RES}}").replace("13/10/2026", "{{D_RES}}")
# a data 14/10/2026 (Documentos/Galeria) é manual e permanece.

out = raiz / "templates" / "ouvidoria.template.html"
out.write_text(h, encoding="utf8")
restos = sorted(set(re.findall(r"\b\d{2}/\d{2}/2026\b", re.sub(r"<script id=.*?</script>", "", h, flags=re.S))))
print("template gerado:", out, "| datas fixas restantes:", restos)
print("tokens:", sorted(set(re.findall(r"\{\{(\w+)\}\}", h))))
