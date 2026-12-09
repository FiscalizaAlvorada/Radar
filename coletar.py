"""Coleta os dados oficiais da Câmara Municipal de Alvorada (RS).

Fonte: portal legislativo da Câmara (EPROCLEG / Cittatec), API pública
https://cmalvorada.cittatec.com.br/api/portal-publico/public/

Grava dados/bruto.json. Se a coleta vier incompleta ou estranha, sai com erro
e NÃO substitui o arquivo anterior: o site continua com a última versão boa.
Usa só a biblioteca padrão do Python.
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone

BASE = "https://cmalvorada.cittatec.com.br/api/portal-publico/public/"
TENANT = "cmalvorada"
LEGISLATURA = 4          # 2025-2028
ANO_INICIAL = 2025
PAUSA = 0.4              # segundos entre pedidos: coleta devagar, sem pesar no servidor
SAIDA = "dados/bruto.json"
UA = "RadarAlvorada/1.0 (robo de dados abertos; coleta 1 vez por dia)"

erros = []


def pedir(caminho, corpo=None, tentativas=4):
    url = BASE + caminho
    dados = json.dumps(corpo).encode() if corpo is not None else None
    for t in range(tentativas):
        req = urllib.request.Request(url, data=dados, method="POST" if dados else "GET")
        req.add_header("ID-Tenant", TENANT)
        req.add_header("User-Agent", UA)
        req.add_header("Accept", "application/json")
        if dados:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                resposta = json.load(r)
            time.sleep(PAUSA)
            return resposta
        except Exception as e:  # noqa: BLE001
            print(f"  tentativa {t + 1} falhou em {caminho[:70]}: {e}", file=sys.stderr)
            time.sleep(5 * (t + 1))
    erros.append(caminho)
    return None


def proposicoes_do_ano(ano):
    campos = ("id titulo descricao dataProtocolo statusTramitacao { description } "
              "autores { id nome participacao { name } }")
    todas = []
    for pagina in range(1000):
        q = (f'query {{ proposicoes(page: {pagina}, size: 50, filters: '
             f'[{{key: ANO, value: "[{ano},{ano}]"}}]) {{ {campos} }} }}')
        r = pedir("graphql", {"query": q})
        if r is None or "data" not in r:
            erros.append(f"graphql {ano} pagina {pagina}")
            break
        lote = r["data"]["proposicoes"] or []
        todas += lote
        if len(lote) < 50:
            break
    return todas


def texto(x):
    return (x or "").strip()


def main():
    anos = list(range(ANO_INICIAL, datetime.now().year + 1))
    print("Vereadores...")
    ver = pedir(f"legislaturas/{LEGISLATURA}/parlamentares?ATIVO=false") or []

    print("Sessões...")
    sessoes = []
    for ano in anos:
        for p in range(50):
            r = pedir(f"sessoes-plenarias?page={p}&size=50&INTERNA=false&ANO={ano}")
            if not r:
                break
            sessoes += r["content"]
            if r.get("last", True):
                break

    saida_sessoes = []
    for i, s in enumerate(sessoes, 1):
        print(f"  sessão {i}/{len(sessoes)}: {s['titulo']}")
        pres = pedir(f"sessoes-plenarias/{s['id']}/parlamentares") or []
        vot = pedir(f"sessoes-plenarias/{s['id']}/votacoes") or []
        itens = []
        for v in vot:
            vv = v.get("votacao") or {}
            pr = v.get("processo") or {}
            votos = []
            if vv.get("id") and not vv.get("secreta"):
                votos = pedir(f"votacoes/{vv['id']}/votos") or []
            itens.append({
                "id": vv.get("id"), "titulo": vv.get("titulo"),
                "proc": pr and {"id": pr.get("id"), "titulo": pr.get("titulo"),
                                "desc": texto(pr.get("descricao"))[:400],
                                "autores": [texto(a.get("nome")) for a in pr.get("autoria") or []]},
                "resultado": (vv.get("resultado") or {}).get("description"),
                "secreta": vv.get("secreta"), "simbolica": vv.get("simbolica"),
                "placar": [vv.get("favoraveis"), vv.get("contrarios"), vv.get("abstidos"), vv.get("ausentes")],
                "votos": [[x.get("idPessoa"), (x.get("voto") or {}).get("name")] for x in votos],
            })
        saida_sessoes.append({
            "id": s["id"], "titulo": s["titulo"], "data": s["dataSessao"],
            "mostraPresenca": s.get("mostraPresenca"),
            "presencas": [[p["idPessoa"], p["nome"], 1 if p.get("estevePresente") else 0] for p in pres],
            "votacoes": itens,
        })

    print("Proposições...")
    props = []
    for ano in anos:
        lote = proposicoes_do_ano(ano)
        print(f"  {ano}: {len(lote)}")
        props += lote

    novo = {
        "fonte": "https://cmalvorada.cittatec.com.br",
        "coletadoEm": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "vereadores": [{"id": v["id"], "idPessoa": v["idPessoa"], "nome": v["nome"],
                        "partido": (v.get("partido") or {}).get("sigla"),
                        "cargo": (v.get("cargo") or {}).get("descricao"),
                        "ativo": v.get("ativo"), "imagem": v.get("imagem")} for v in ver],
        "sessoes": saida_sessoes,
        "proposicoes": [{"id": p["id"], "t": p["titulo"], "d": texto(p.get("descricao")),
                         "dt": p.get("dataProtocolo"),
                         "st": (p.get("statusTramitacao") or {}).get("description"),
                         "a": [[a.get("id"), texto(a.get("nome")), (a.get("participacao") or {}).get("name")]
                               for a in p.get("autores") or []]} for p in props],
    }

    # ---- trava de qualidade: só grava se a coleta parece completa ----
    problemas = []
    if erros:
        problemas.append(f"{len(erros)} pedidos falharam (ex.: {erros[:3]})")
    if len(novo["vereadores"]) < 17:
        problemas.append(f"só {len(novo['vereadores'])} vereadores")
    if os.path.exists(SAIDA):
        velho = json.load(open(SAIDA, encoding="utf-8"))
        for chave in ("sessoes", "proposicoes"):
            a, b = len(velho[chave]), len(novo[chave])
            if b < a * 0.98:
                problemas.append(f"{chave} caiu de {a} para {b}")
    if any(not s["presencas"] for s in novo["sessoes"] if "ORDIN" in s["titulo"]):
        problemas.append("há sessão ordinária sem lista de presença")

    if problemas:
        print("COLETA RECUSADA, site mantido como estava:", *problemas, sep="\n- ", file=sys.stderr)
        sys.exit(1)

    os.makedirs("dados", exist_ok=True)
    with open(SAIDA + ".tmp", "w", encoding="utf-8") as f:
        json.dump(novo, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(SAIDA + ".tmp", SAIDA)
    print(f"OK: {len(novo['sessoes'])} sessões, {len(novo['proposicoes'])} proposições")


if __name__ == "__main__":
    main()
