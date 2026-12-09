"""Lê as planilhas exportadas do Portal da Transparência (pasta gastos/) e gera
site/dados/gastos.json.

Planilhas aceitas (exportadas em .xls, com qualquer nome de arquivo):
- "Funcionário x Lotação"            -> onde cada pessoa trabalha (mês/ano)
- "Relação Funcionário x Pagamentos" -> quanto cada pessoa recebeu (mês/ano)
- "Despesas com Diárias"             -> diárias pagas (ano); pode haver um arquivo por ano

O tipo de cada planilha é reconhecido pelo título dentro dela. Se houver mais de
uma lotação ou folha, vale a do mês mais recente.
Regras (as mesmas para todos):
- Custo mensal do gabinete = subsídio do vereador + total bruto pago no mês às
  pessoas lotadas no gabinete dele (inclui férias, 13º e rescisão pagos no mês).
- Presidência, Vice-Presidência, comissões, procuradorias e setores administrativos
  não são gabinete de vereador e aparecem à parte.
- Os nomes dos assessores não são publicados no site: só cargo, vínculo e valor.
"""
import glob
import json
import re
import sys
import unicodedata

import xlrd

PASTA = "gastos"
LEGIS = "dados/bruto.json"
SAIDA = "site/dados/gastos.json"
PORTAL = "https://camaraalvorada.atende.net/transparencia/item/"
VAZIAS = {"DE", "DA", "DO", "DOS", "DAS", "E"}
PREFIXOS = {"VEREADOR", "VEREADORA", "VER", "DIRETORA", "PROF", "PROFESSOR", "GAB", "GABINETE"}


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z ]", " ", s)


def fichas(s):
    return set(norm(s).split()) - VAZIAS - PREFIXOS


def ler(arq):
    sh = xlrd.open_workbook(arq).sheet_by_index(0)
    linhas = [[c.value for c in sh.row(r)] for r in range(sh.nrows)]
    topo = " ".join(str(v) for l in linhas[:5] for v in l)
    m = re.search(r"M[eê]s/Ano Igual (\d{2})/(\d{4})", topo)
    a = re.search(r"Ano Igual (\d{4})", topo)
    if "Lota" in topo:
        tipo = "lotacao"
    elif "Pagam" in topo:
        tipo = "folha"
    elif "Di" in topo and "rias" in topo:
        tipo = "diarias"
    else:
        tipo = None
    cab = next(i for i, l in enumerate(linhas) if str(l[0]).strip() in ("Nome Funcionário", "Matrícula - Funcionário", "Entidade"))
    nomes = linhas[cab]
    corpo = [l for l in linhas[cab + 1:] if str(l[0]).strip() and not str(l[0]).startswith(("Total de Registros", "IPM Sistemas", "Atende.Net"))]
    col = {str(n).strip(): i for i, n in enumerate(nomes) if str(n).strip()}
    periodo = f"{m.group(2)}-{m.group(1)}" if m else (a.group(1) if a else "")
    return tipo, periodo, col, corpo


def main():
    planilhas = {"lotacao": [], "folha": [], "diarias": []}
    for arq in sorted(glob.glob(f"{PASTA}/*.xls")):
        try:
            tipo, periodo, col, corpo = ler(arq)
        except Exception as e:  # noqa: BLE001
            print(f"AVISO: não consegui ler {arq}: {e}", file=sys.stderr)
            continue
        if tipo:
            planilhas[tipo].append((periodo, col, corpo, arq))
            print(f"{arq}: {tipo} {periodo} ({len(corpo)} linhas)")
    if not planilhas["lotacao"] or not planilhas["folha"]:
        print("Sem planilhas de lotação e folha: gastos não gerados.", file=sys.stderr)
        return

    per_l, cl, lot, _ = max(planilhas["lotacao"])
    per_f, cf, fol, _ = max(planilhas["folha"])

    # ---- vereadores do sistema legislativo (para ligar nomes) ----
    d = json.load(open(LEGIS, encoding="utf-8"))
    civil = {p[0]: p[1] for s in d["sessoes"] for p in s["presencas"]}
    ver = {}
    for v in d["vereadores"]:
        ver[v["idPessoa"]] = {"apelido": v["nome"], "civil": civil.get(v["idPessoa"], "")}

    def pessoa_para_id(nome):
        f = fichas(nome)
        notas = sorted(((len(f & (fichas(x["civil"]) | fichas(x["apelido"]))), pid) for pid, x in ver.items()), reverse=True)
        if notas and notas[0][0] >= 2 and (len(notas) == 1 or notas[1][0] < notas[0][0]):
            return notas[0][1]
        return None

    def gabinete_para_id(local):
        if not re.match(r"\s*gab", local, re.I) or re.search(r"presid", local, re.I):
            return None
        f = fichas(local)
        achados = [pid for pid, x in ver.items() if f and f <= (fichas(x["civil"]) | fichas(x["apelido"]))]
        return achados[0] if len(achados) == 1 else None

    # ---- folha: soma por nome (há quem tenha dois contratos) ----
    pago = {}
    for l in fol:
        nome = str(l[cf["Nome Funcionário"]]).strip()
        bruto = float(l[cf["Total - Bruto"]] or 0)
        x = pago.setdefault(nome, {"bruto": 0.0, "cargo": str(l[cf["Cargo"]]).strip(), "regime": str(l[cf["Regime"]]).strip()})
        x["bruto"] += bruto

    # ---- lotação ----
    nomes_lotados = {str(l[cl["Nome Funcionário"]]).strip() for l in lot}
    sem_lotacao = [p for n, p in pago.items() if n not in nomes_lotados]
    gab = {}
    fora = {}
    sem_par = set()
    for l in lot:
        nome = str(l[cl["Nome Funcionário"]]).strip()
        local = re.sub(r"\s+", " ", str(l[cl["Local Trabalho"]])).strip()
        regime = str(l[cl["Regime"]]).strip()
        p = pago.get(nome, {"bruto": 0.0, "cargo": "", "regime": regime})
        if regime.startswith("Vereador"):
            continue
        pid = gabinete_para_id(local) if local else None
        if local.lower().startswith("gab") and pid is None and "presid" not in local.lower():
            sem_par.add(local)
        item = [p["cargo"] or "Cargo não informado", regime, round(p["bruto"], 2), str(l[cl["Situação"]]).strip()]
        if pid:
            g = gab.setdefault(pid, {"locais": set(), "equipe": []})
            g["locais"].add(local)
            g["equipe"].append(item)
        else:
            fora.setdefault(local or "Sem local informado", []).append(item)

    subsidio = {}
    for nome, p in pago.items():
        if p["cargo"] == "Vereador":
            pid = pessoa_para_id(nome)
            if pid:
                subsidio[pid] = round(p["bruto"], 2)
            else:
                sem_par.add(nome)

    # ---- diárias (todos os anos enviados, sem repetir empenho) ----
    diarias, vistos = [], set()
    for ano, c, corpo, _ in planilhas["diarias"]:
        for l in corpo:
            emp = str(l[c["Empenho"]]).strip()
            nome = str(l[c["Credor"]]).strip()
            if not nome or emp in vistos:
                continue
            vistos.add(emp)
            data = l[c["Emissão"]]
            if isinstance(data, float):
                data = xlrd.xldate.xldate_as_datetime(data, 0).date().isoformat()
            valor = float(l[c["Valor Diárias"]] or 0)
            transp = float(l[c["Valor Transporte"]] or 0) if "Valor Transporte" in c else 0.0
            diarias.append({"pid": pessoa_para_id(nome), "nome": nome.title(), "empenho": emp, "data": str(data),
                            "valor": round(valor, 2), "transporte": round(transp, 2)})

    # ---- totais ----
    def soma(itens):
        return round(sum(i[2] for i in itens), 2)

    folha_total = round(sum(p["bruto"] for p in pago.values()), 2)
    por_regime = {}
    for p in pago.values():
        por_regime[p["regime"]] = round(por_regime.get(p["regime"], 0) + p["bruto"], 2)

    gabinetes = []
    for pid in ver:
        g = gab.get(pid)
        if not g and pid not in subsidio:
            continue
        equipe = g["equipe"] if g else []
        gabinetes.append({
            "id": pid, "locais": sorted(g["locais"]) if g else [],
            "subsidio": subsidio.get(pid, 0.0), "equipe": sorted(equipe, key=lambda i: -i[2]),
            "pessoas": len(equipe), "ccs": sum(1 for i in equipe if i[1] == "Cargo de Confiança"),
            "estagiarios": sum(1 for i in equipe if i[1] == "Estagiário"),
            "custoEquipe": soma(equipe), "custo": round(subsidio.get(pid, 0.0) + soma(equipe), 2),
        })
    gabinetes.sort(key=lambda g: -g["custo"])

    por_pessoa = {}
    for x in diarias:
        k = x["pid"] or x["nome"]
        r = por_pessoa.setdefault(k, {"pid": x["pid"], "nome": x["nome"], "total": 0.0, "qtd": 0})
        r["total"] = round(r["total"] + x["valor"], 2)
        r["qtd"] += 1
    ranking = sorted(por_pessoa.values(), key=lambda r: -r["total"])

    anos_d = sorted({a for a, *_ in planilhas["diarias"]})
    saida = {
        "folhaMes": per_f, "lotacaoMes": per_l, "diariasAnos": anos_d,
        "fontes": {"lotacao": PORTAL + "funcionario-x-lotacao", "folha": PORTAL + "relacao-funcionario-x-pagamentos",
                   "diarias": PORTAL + "despesas-com-diarias", "passagens": PORTAL + "empenhos-emitidos-despesa-com-passagens"},
        "folhaTotal": folha_total, "folhaPessoas": len(pago), "porRegime": por_regime,
        "gabinetes": gabinetes,
        "semLotacao": [len(sem_lotacao), round(sum(p["bruto"] for p in sem_lotacao), 2)],
        "outros": sorted(([k, len(v), soma(v)] for k, v in fora.items()), key=lambda x: -x[2]),
        "diarias": sorted(diarias, key=lambda x: x["data"], reverse=True),
        "diariasTotal": round(sum(x["valor"] for x in diarias), 2), "diariasRanking": ranking,
    }
    with open(SAIDA, "w", encoding="utf-8") as f:
        json.dump(saida, f, ensure_ascii=False, separators=(",", ":"))
    print(f"gastos: folha {per_f}, {len(gabinetes)} gabinetes, {len(diarias)} diárias")
    if sem_par:
        print("AVISO: não liguei a nenhum vereador:", sorted(sem_par), file=sys.stderr)


if __name__ == "__main__":
    main()
