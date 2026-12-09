"""Transforma dados/bruto.json nos arquivos que o site lê (site/dados/).

Regras (as mesmas para todos os vereadores):
- Presença: só sessões ordinárias e extraordinárias com lista de presença
  registrada no sistema. Se a Câmara não registrou a lista, a sessão não conta.
- Votos: como o sistema registrou cada voto nominal.
- Propostas: documentos em que o vereador aparece como autor ou coautor.
"""
import json
import os
import re
import sys
import unicodedata

ENTRADA = "dados/bruto.json"
SAIDA = "site/dados"
PORTAL = "https://cmalvorada.cittatec.com.br/portal-legislativo"

# Grupos pelo tipo oficial do documento, em linguagem simples
GRUPOS = [
    ("providencia", "Pedidos de providência", r"^PEDIDO DE PROVID"),
    ("lei", "Projetos de lei", r"^(PROJETO DE LEI|PROJETO LEI|PROPOSTA DE EMENDA|PROJETO DE SUBSTITUTIVO)"),
    ("requerimento", "Requerimentos", r"^REQUERIMENTO"),
    ("indicacao", "Indicações", r"^INDICA"),
    ("mocao", "Moções", r"^MO[CÇ][AÃ]O"),
    ("decreto", "Decretos e resoluções", r"^PROJETO DE (DECRETO|RESOLU)"),
    ("outros", "Emendas, pareceres e outros", r"."),
]
SESSAO_CONTA = re.compile(r"ORDIN|EXTRAORDIN")
VAZIAS = {"DE", "DA", "DO", "DOS", "DAS", "E"}
PREFIXOS = {"VEREADOR", "VEREADORA", "VER", "DIRETORA", "PROF", "PROFESSOR"}


def norm(s):
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z ]", " ", s)


def fichas(s, tirar_prefixo=True):
    t = set(norm(s).split()) - VAZIAS
    return t - PREFIXOS if tirar_prefixo else t


def apelido(nome):
    n = re.sub(r"^\s*(VEREADORA?|VER\.)\s+", "", nome.strip(), flags=re.I)
    return " ".join(w if w in {"de", "da", "do", "dos"} else w.capitalize() for w in n.lower().split())


def grupo(titulo):
    for chave, _, rx in GRUPOS:
        if re.search(rx, titulo or ""):
            return chave
    return "outros"


def main():
    d = json.load(open(ENTRADA, encoding="utf-8"))
    civil = {}
    for s in d["sessoes"]:
        for pid, nome, _ in s["presencas"]:
            civil[pid] = nome.strip()

    ver = {}
    for v in d["vereadores"]:
        pid = v["idPessoa"]
        ver[pid] = {
            "id": pid, "nome": apelido(v["nome"]), "civil": civil.get(pid, "").title(),
            "partido": v["partido"], "cargo": v["cargo"], "ativo": bool(v["ativo"]), "foto": v["imagem"],
            "_fichas": fichas(v["nome"]) | fichas(civil.get(pid, "")),
            "pres": [], "votos": [], "props": [],
        }

    # --- quem é o autor de cada proposta (casamento por nome) ---
    cache, sem_par = {}, set()

    def autor_para_id(nome):
        if nome not in cache:
            f = fichas(nome)
            achados = [pid for pid, v in ver.items() if f and f <= v["_fichas"]]
            cache[nome] = achados[0] if len(achados) == 1 else None
            if cache[nome] is None and re.match(r"\s*VER", nome, re.I):
                sem_par.add(nome)
        return cache[nome]

    for p in d["proposicoes"]:
        vistos = set()
        for _aid, nome, papel in p["a"]:
            pid = autor_para_id(nome)
            if pid and pid not in vistos and papel in ("AUTOR", "COAUTOR"):
                vistos.add(pid)
                ver[pid]["props"].append([p["id"], p["t"], p["d"][:600], (p["dt"] or "")[:10],
                                          p["st"] or "", grupo(p["t"]), 1 if papel == "COAUTOR" else 0])

    # --- presença e votos ---
    sessoes_validas = 0
    for s in sorted(d["sessoes"], key=lambda s: s["data"]):
        data = s["data"][:10]
        if SESSAO_CONTA.search(s["titulo"]) and s["presencas"]:
            sessoes_validas += 1
            uma_vez = {}
            for pid, _, presente in s["presencas"]:  # a lista às vezes repete a pessoa
                uma_vez[pid] = max(uma_vez.get(pid, 0), presente)
            for pid, presente in uma_vez.items():
                if pid in ver:
                    ver[pid]["pres"].append([s["id"], s["titulo"], data, presente])
        for v in s["votacoes"]:
            if not v["votos"]:
                continue
            pr = v["proc"] or {"id": None, "titulo": v.get("titulo") or "Votação sem documento ligado no sistema", "desc": ""}
            ja = set()
            for pid, voto in v["votos"]:
                if pid in ver and pid not in ja:
                    ja.add(pid)
                    ver[pid]["votos"].append([s["id"], data, pr["id"], pr["titulo"],
                                              pr["desc"][:300], v["resultado"] or "", voto])

    os.makedirs(SAIDA, exist_ok=True)
    resumo = []
    for v in ver.values():
        if not (v["pres"] or v["votos"] or v["props"]):
            continue
        contagem = {k: 0 for k, _, _ in GRUPOS}
        for p in v["props"]:
            contagem[p[5]] += 1
        votos = {}
        for x in v["votos"]:
            votos[x[6]] = votos.get(x[6], 0) + 1
        presente = sum(x[3] for x in v["pres"])
        resumo.append({
            "id": v["id"], "nome": v["nome"], "civil": v["civil"], "partido": v["partido"],
            "cargo": v["cargo"], "ativo": v["ativo"], "foto": v["foto"],
            "sessoes": len(v["pres"]), "presente": presente,
            "votos": votos, "props": len(v["props"]), "grupos": contagem,
        })
        v["props"].sort(key=lambda p: p[3], reverse=True)
        v["votos"].sort(key=lambda x: x[1], reverse=True)
        v["pres"].sort(key=lambda x: x[2], reverse=True)
        with open(f"{SAIDA}/v{v['id']}.json", "w", encoding="utf-8") as f:
            json.dump({"pres": v["pres"], "votos": v["votos"], "props": v["props"]},
                      f, ensure_ascii=False, separators=(",", ":"))

    resumo.sort(key=lambda r: (not r["ativo"], r["nome"]))
    datas = sorted(s["data"][:10] for s in d["sessoes"])
    with open(f"{SAIDA}/resumo.json", "w", encoding="utf-8") as f:
        json.dump({
            "atualizado": d["coletadoEm"], "portal": PORTAL,
            "periodo": [datas[0], datas[-1]] if datas else None,
            "sessoes": sessoes_validas, "totalProps": len(d["proposicoes"]),
            "grupos": [[k, nome] for k, nome, _ in GRUPOS], "vereadores": resumo,
        }, f, ensure_ascii=False, separators=(",", ":"))

    print(f"{len(resumo)} vereadores, {sessoes_validas} sessões contadas")
    if sem_par:
        print("AVISO: autores com nome de vereador que não foram ligados a ninguém:", sorted(sem_par), file=sys.stderr)


if __name__ == "__main__":
    main()
