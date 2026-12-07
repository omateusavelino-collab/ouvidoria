"""Gera CSVs sintéticos (no formato do Fala.BR) para testar o extrator sem acesso à internet."""
import io, random, zipfile, pathlib
import pandas as pd

ORG = "MCOM – Ministério das Comunicações"
OUTRO = "MEC – Ministério da Educação"


def _d(dt):
    return dt.strftime("%d/%m/%Y")


def gerar(pasta: pathlib.Path, seed=7):
    rnd = random.Random(seed)
    pasta.mkdir(parents=True, exist_ok=True)
    base = pd.Timestamp("2026-11-10")
    # ---------------- ouvidoria
    linhas = []
    tipos = ["Solicitação"] * 8 + ["Denúncia"] * 6 + ["Reclamação"] * 3 + ["Elogio", "Sugestão"]
    assuntos = ["TV, Radiodifusão e outras mídias"] * 5 + ["Gestão de Pessoas"] * 2 + ["Telecomunicações", None]
    for i in range(600):
        reg = pd.Timestamp(f"{rnd.choice([2022, 2024, 2025, 2026])}-01-01") + pd.Timedelta(days=rnd.randint(0, 300))
        if reg > base:
            reg = base - pd.Timedelta(days=rnd.randint(0, 20))
        dias = rnd.randint(3, 30)
        sit = rnd.choice(["Respondida", "Respondida", "Respondida", "Arquivada", "Em tratamento"])
        resp = reg + pd.Timedelta(days=dias) if sit != "Em tratamento" and reg + pd.Timedelta(days=dias) <= base else None
        if resp is None and sit == "Respondida":
            sit = "Em tratamento"
        sat = rnd.choice(["Muito satisfeito", "Satisfeito", "Regular", "Insatisfeito", "Muito insatisfeito", None, None, None])
        linhas.append({
            "Data Registro": _d(reg), "Data Prazo Resposta": _d(reg + pd.Timedelta(days=30)),
            "Data Resposta": _d(resp) if resp is not None else "", "Faixa Etária": rnd.choice(["20 a 29 anos", "40 a 49 anos", "60 a 69 anos", "Não informado", "Até 19 anos"]),
            "Raça/Cor": rnd.choice(["Branca", "Parda", "Preta", "Não informado"]), "Gênero": rnd.choice(["Masculino", "Feminino", "Não informado"]),
            "Município Manifestante": "X", "UF do Município Manifestante": rnd.choice(["SP", "DF", "MG", "Não informado"]),
            "Tipo Manifestação": rnd.choice(tipos), "Código Órgão Siorg": "1", "Código do Órgão": "1",
            "Nome Órgão": ORG if i % 6 else OUTRO, "Assunto": rnd.choice(assuntos) or "",
            "Dias para Resolução": dias if resp is not None else "", "Dias de Atraso": 0, "Formulário": "x", "Situação": sit,
            "Esfera": "Federal", "Serviço": rnd.choice(["Encaminhada a outro órgão", "Atendimento"]), "Outro Serviço": "",
            "Demanda Atendida": "Sim" if resp is not None else "", "Satisfação": sat or "",
        })
    df = pd.DataFrame(linhas)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("manifestacoes.csv", df.to_csv(sep=";", index=False).encode("latin-1", errors="replace"))
    (pasta / "ouvidoria.zip").write_bytes(buf.getvalue())

    # ---------------- LAI pedidos (UTF-16, tab) e recursos
    ped, rec = [], []
    decs = ["Acesso Concedido"] * 8 + ["Acesso Parcialmente Concedido", "Acesso Negado", "Informação Inexistente"]
    for i in range(400):
        reg = pd.Timestamp("2021-01-01") + pd.Timedelta(days=rnd.randint(0, 1800))
        reg = min(reg, base)
        dias = rnd.randint(2, 25)
        resp = reg + pd.Timedelta(days=dias)
        resp = resp if resp <= base else None
        ped.append({"IdPedido": 1000 + i, "ProtocoloPedido": f"P{i}", "Esfera": "Federal", "UF": "", "Municipio": "",
                    "OrgaoDestinatario": ORG if i % 5 else OUTRO, "Situacao": "Respondido" if resp is not None else "Em Tramitação",
                    "DataRegistro": _d(reg), "PrazoAtendimento": _d(reg + pd.Timedelta(days=20)), "FoiProrrogado": "Não",
                    "FoiReencaminhado": "Não", "FormaResposta": "x", "OrigemSolicitacao": "Internet", "IdSolicitante": rnd.randint(1, 150),
                    "AssuntoPedido": rnd.choice(["Telecomunicações", "Transparência", "Gestão de Pessoas", "Legislação", "Outros em Comunicações", "Cultura"]),
                    "SubAssuntoPedido": "", "Tag": "", "DataResposta": _d(resp) if resp is not None else "",
                    "Decisao": rnd.choice(decs) if resp is not None else "", "EspecificacaoDecisao": ""})
        if i % 9 == 0 and resp is not None:
            for inst in ["1ª Instância", "2ª Instância", "CGU"][: rnd.randint(1, 3)]:
                rec.append({"IdRecurso": len(rec) + 1, "IdRecursoPrecedente": "", "IdPedido": 1000 + i, "IdSolicitante": 1,
                            "ProtocoloPedido": f"P{i}", "Esfera": "Federal", "UF": "", "Municipio": "", "OrgaoPedido": ORG,
                            "OrgaoDestinatario": ORG if inst != "CGU" else "CGU – Controladoria-Geral da União", "Instancia": inst,
                            "Situacao": "Respondido", "DataRegistro": _d(resp), "PrazoAtendimento": _d(resp + pd.Timedelta(days=5)),
                            "OrigemSolicitacao": "Internet", "TipoRecurso": "x", "DataResposta": _d(min(resp + pd.Timedelta(days=4), base)),
                            "TipoResposta": rnd.choice(["Deferido", "Indeferido", "Parcialmente deferido", "Não conhecimento", "Perda de objeto"]),
                            "EspecificacaoRecurso": "", "DetalhamentoRecurso": "", "InformacaoConcedida": ""})
    for nome, dados in (("pedidos", ped), ("recursos", rec)):
        csv = pd.DataFrame(dados).to_csv(sep="\t", index=False).encode("utf-16")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(f"20261110_{nome}_2026.csv", csv)
        (pasta / f"{nome}_2026.zip").write_bytes(buf.getvalue())
    return pasta


if __name__ == "__main__":
    import sys
    gerar(pathlib.Path(sys.argv[1]))
