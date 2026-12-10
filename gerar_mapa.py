"""Liga cada pedido de providência a rua, bairro e tema, e gera os dados do mapa.

Entrada: dados/bruto.json (coleta diária) e dados/mapa-alvorada.json (contornos
do OpenStreetMap, fixo). Saída: site/dados/mapa.json (resumo leve) e
site/dados/pedidos.json (lista para a busca).

Regras (as mesmas para todos os vereadores):
- Bairro: o primeiro nome de bairro conhecido que aparece no texto do pedido.
  Variações de grafia (Formoza/Formosa, Jd./Jardim, Passo Feijó...) contam como
  o mesmo bairro. Se nenhum aparece, o pedido fica "sem bairro identificado".
- Rua: o nome que vem depois de Rua, Avenida, Travessa, Estrada, Beco ou Passagem.
- Tema: pela primeira palavra-chave encontrada (lista TEMAS abaixo).
- Pedido que volta: mesmo tema, na mesma rua, pedido 3 vezes ou mais.
  Isso não prova que a Prefeitura deixou de atender.
"""
import json
import math
import re
import unicodedata

PEDIDO = re.compile(r"^PEDIDO DE PROVID")

# nome no site: variações que aparecem nos textos (já sem acento, minúsculas)
BAIRROS = {
    "Aparecida": ["aparecida", "aparecido", "vila aparecida"],
    "Jardim Aparecida": ["jardim aparecida", "jd aparecida", "jd. aparecida", "j. aparecida"],
    "Maria Regina": ["maria regina"],
    "Jardim Algarve": ["jardim algarve", "jd algarve", "jd. algarve", "j. algarve", "algarve"],
    "Piratini": ["piratini", "jardim piratini"],
    "Umbu": ["umbu"],
    "Bela Vista": ["bela vista"],
    "Portal da Bela Vista": ["portal da bela vista", "portal bela vista"],
    "Sumaré": ["sumare"],
    "Formosa": ["formosa", "formoza"],
    "Americana": ["americana"],
    "Nova Americana": ["nova americana"],
    "Maringá": ["maringa"],
    "Passo do Feijó": ["passo do feijo", "passo feijo", "passo da feijo"],
    "Intersul": ["intersul"],
    "Tijuca": ["tijuca"],
    "Stella Maris": ["stella maris", "stela maris"],
    "Jardim Porto Alegre": ["jardim porto alegre", "jd porto alegre", "jd. porto alegre"],
    "Porto Verde": ["porto verde"],
    "Nova Alvorada": ["nova alvorada"],
    "Jardim Alvorada": ["jardim alvorada", "jd alvorada", "jd. alvorada"],
    "Santa Bárbara": ["santa barbara"],
    "Onze de Abril": ["11 de abril", "onze de abril"],
    "São Pedro": ["sao pedro"],
    "Campos Verdes": ["campos verdes"],
    "Salomé": ["salome"],
    "Fontoura": ["fontoura"],
    "Vila Tupã": ["vila tupa", "tupa"],
    "Sítio dos Açudes": ["sitio dos acudes"],
    "Vila Augusta": ["vila augusta"],
    "Santa Helena": ["santa helena"],
    "Reprise": ["reprise", "clovis reprise"],
    "Vista Alegre": ["vista alegre"],
    "Caxambu": ["caxambu"],
    "Santa Isabel": ["santa isabel", "vila isabel"],
    "Estância Grande": ["estancia grande"],
    "Torotama": ["torotama", "torrotama"],
    "Passo da Figueira": ["passo da figueira"],
    "Centro": ["centro"],
    "Cocão": ["cocao"],
    "Industrial": ["distrito industrial", "bairro industrial"],
}

TEMAS = [
    ("Iluminação", r"lampada|iluminac|luminaria|poste|refletor|luz "),
    ("Buracos e ruas", r"buraco|tapa|asfalt|pavimenta|patrol|cascalh|saibr|calcament|recap|paralelep|britagem|nivelamento|pista"),
    ("Esgoto e alagamentos", r"esgoto|bueiro|boca de lobo|desentup|drenag|alagament|valo|vala|tubula|arroio|sanga|cano|canaliza|hidrojat"),
    ("Limpeza e lixo", r"lixo|entulho|limpeza|capina|rocad|rocagem|varri|recolhiment|container|conteiner"),
    ("Árvores e praças", r"poda|arvore|galho|praca|pracinha|corte de"),
    ("Trânsito e sinalização", r"quebra.?mola|redutor|lombada|sinaliza|placa|faixa de|semaforo|parada de onibus|abrigo"),
    ("Água", r"agua|corsan|hidrante|vazamento"),
]

L = "a-zà-ÿ0-9"
RUA = re.compile(
    r"(?<![a-zà-ÿ])(rua|r\.|avenida|av\.?|travessa|tv\.?|estrada|beco|passagem|alameda|acesso)\s+"
    r"([" + L + r"][" + L + r" .'\-]{2,60}?)"
    r"(?=\s*(?:,|;|\(|\bn[oº°.]?\s*\d|\bnº|\bn°|\bnúmero|\bnumero|\d|\bbairro|\bb\.|\besquina|\bentre|\bpróximo|\bproximo|\bem frente|\bnesta|\bjunto|\bperto|\bao lado|\baté|\bate|\s-\s|\.\s|\.$|\s+e\s+(?:a\s+)?(?:rua|av|travessa)|\s+com\s|\s+travessa\b|\s+na\s+altura|\s+na\s+rua|\s+enfrente|\s+em\s+frente|$))"
)

def tira_acento(s):
    return unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()


def bairro_de(t):
    melhor = None
    for nome, vars_ in BAIRROS.items():
        for v in vars_:
            m = re.search(r"(?<![a-z])" + re.escape(v) + r"(?![a-z])", t)
            if m and (melhor is None or m.start() < melhor[0] or (m.start() == melhor[0] and len(v) > melhor[2])):
                melhor = (m.start(), nome, len(v))
    return melhor[1] if melhor else None


def rua_de(texto):
    m = RUA.search(re.sub(r"\s+", " ", (texto or "").lower()))
    if not m:
        return None
    tipo = m.group(1).rstrip(".")
    tipo = {"r": "Rua", "rua": "Rua", "av": "Avenida", "avenida": "Avenida", "tv": "Travessa",
            "travessa": "Travessa"}.get(tipo, tipo.capitalize())
    nome = m.group(2).strip(" .-'")
    nome = re.sub(r"^(rua|avenida|travessa|av\.?|r\.)\s+", "", nome)
    nome = re.sub(r"\s+(n|no|nº|n°)$", "", nome)
    if len(nome) < 3 or nome in ("principal", "da escola", "sem nome"):
        return None
    return f"{tipo} " + " ".join(w if w in {"de", "da", "do", "dos", "das", "e"} else w[:1].upper() + w[1:] for w in nome.split())


def tema_de(t):
    sem = re.sub(r"[^a-z ]", " ", t)
    sem = re.sub(r"\b(pedido|pedidos|de|da|providencia|providencias|previdencia)\b", " ", sem)
    if len(sem.split()) < 3:
        return "Sem descrição no resumo"
    for nome, rx in TEMAS:
        if re.search(rx, t):
            return nome
    return "Outros"


def pedidos(bruto):
    saida = []
    for p in bruto["proposicoes"]:
        if not PEDIDO.match(p["t"] or ""):
            continue
        t = tira_acento(p["d"])
        autores = [a[1] for a in p["a"] if a[2] in ("AUTOR", "COAUTOR")]
        saida.append({"id": p["id"], "t": p["t"], "d": p["d"][:400], "dt": (p["dt"] or "")[:10],
                      "st": p["st"] or "", "a": autores,
                      "b": bairro_de(t), "r": rua_de(p["d"]), "tm": tema_de(t)})
    return saida


# Onde cada bairro citado aparece no mapa (região do OpenStreetMap).
# Só quando o próprio OpenStreetMap registra o lugar como bairro, localidade ou
# loteamento dentro daquela região. Os demais ficam na lista "sem contorno".
REGIAO = {
    "Aparecida": "Aparecida", "Jardim Aparecida": "Aparecida", "Jardim Alvorada": "Aparecida",
    "Maria Regina": "Formosa / Maria Regina", "Formosa": "Formosa / Maria Regina",
    "Jardim Algarve": "Algarve", "Porto Verde": "Algarve",
    "Piratini": "Piratini", "Umbu": "Umbu", "Passo da Figueira": "Umbu",
    "Bela Vista": "Bela Vista", "Sumaré": "Americana / Sumaré", "Americana": "Americana / Sumaré",
    "Intersul": "Intersul", "Centro": "Centro", "Cocão": "Cocão", "Estância Grande": "Estância Grande",
}
FUNDO = {"Estância Grande"}  # distrito que contém outros bairros: desenhado por baixo


def poligonos(geo):
    if not geo:
        return []
    if geo["type"] == "Polygon":
        return [geo["coordinates"]]
    if geo["type"] == "MultiPolygon":
        return geo["coordinates"]
    return []


def main():
    import collections
    bruto = json.load(open("dados/bruto.json", encoding="utf-8"))
    geo = json.load(open("dados/mapa-alvorada.json", encoding="utf-8"))
    ps = pedidos(bruto)

    # ---- desenho: projeção simples (equiretangular corrigida pela latitude) ----
    s_, n_, w_, e_ = map(float, geo["cidade"]["bbox"])
    kx = math.cos(math.radians((s_ + n_) / 2))
    W = 1000
    esc = W / ((e_ - w_) * kx)
    H = round((n_ - s_) * esc)

    def caminho(g):
        partes = []
        for poly in poligonos(g):
            for anel in poly:
                pts = [f"{(lon - w_) * kx * esc:.1f},{(n_ - lat) * esc:.1f}" for lon, lat in anel]
                partes.append("M" + "L".join(pts) + "Z")
        return "".join(partes)

    def centro(g):
        anel = max((p[0] for p in poligonos(g)), key=len)
        xs = [(lon - w_) * kx * esc for lon, lat in anel]
        ys = [(n_ - lat) * esc for lon, lat in anel]
        return [round(sum(xs) / len(xs)), round(sum(ys) / len(ys))]

    regioes = {b["nome"]: b["geo"] for b in geo["regioes"].values() if poligonos(b["geo"])}
    for x in geo["nomes"].get("Centro", []):
        if x.get("geo") and x["cat"] == "boundary":
            regioes["Centro"] = x["geo"]
            break

    # ---- contagens ----
    por_regiao = collections.defaultdict(list)
    sem_contorno = collections.Counter()
    for p in ps:
        if p["b"] and p["b"] in REGIAO:
            por_regiao[REGIAO[p["b"]]].append(p)
        elif p["b"]:
            sem_contorno[p["b"]] += 1

    def resumo(lista):
        return {
            "total": len(lista),
            "temas": collections.Counter(p["tm"] for p in lista).most_common(),
            "autores": collections.Counter(a for p in lista for a in p["a"]).most_common(8),
            "ruas": collections.Counter(p["r"] for p in lista if p["r"]).most_common(8),
            "bairros": collections.Counter(p["b"] for p in lista).most_common(),
        }

    desenho = []
    for nome, g in sorted(regioes.items(), key=lambda kv: (kv[0] not in FUNDO, kv[0])):
        desenho.append({"nome": nome, "d": caminho(g), "c": centro(g), "fundo": nome in FUNDO,
                        **resumo(por_regiao.get(nome, []))})

    # ---- pedidos que voltam: mesma rua + mesmo tema, 3 vezes ou mais ----
    grupos = collections.defaultdict(list)
    for p in ps:
        if p["r"] and p["tm"] not in ("Outros", "Sem descrição no resumo"):
            grupos[(tira_acento(p["r"]), p["tm"])].append(p)
    voltam = []
    for (_, tema), lista in grupos.items():
        if len(lista) >= 3:
            lista.sort(key=lambda p: p["dt"])
            nomes_rua = collections.Counter(p["r"] for p in lista).most_common(1)[0][0]
            bairros = collections.Counter(p["b"] for p in lista if p["b"]).most_common(1)
            voltam.append({"rua": nomes_rua, "tema": tema, "n": len(lista), "bairro": bairros[0][0] if bairros else None,
                           "datas": [p["dt"] for p in lista], "ids": [p["id"] for p in lista],
                           "autores": collections.Counter(a for p in lista for a in p["a"]).most_common()})
    voltam.sort(key=lambda v: (-v["n"], v["rua"]))

    total = len(ps)
    saida = {
        "fonte": geo["fonte"], "viewBox": f"0 0 {W} {H}", "cidade": caminho(geo["cidade"]["geo"]),
        "regioes": desenho,
        "semContorno": sem_contorno.most_common(),
        "total": total, "comBairro": sum(1 for p in ps if p["b"]), "comRua": sum(1 for p in ps if p["r"]),
        "noMapa": sum(len(v) for v in por_regiao.values()),
        "temas": collections.Counter(p["tm"] for p in ps).most_common(),
        "voltam": voltam[:200], "nVoltam": len(voltam),
        "regras": [t[0] for t in TEMAS],
    }
    with open("site/dados/mapa.json", "w", encoding="utf-8") as f:
        json.dump(saida, f, ensure_ascii=False, separators=(",", ":"))
    # lista para a busca: [id, data, bairro, rua, tema, autores, texto]
    with open("site/dados/pedidos.json", "w", encoding="utf-8") as f:
        json.dump([[p["id"], p["dt"], p["b"] or "", p["r"] or "", p["tm"], p["a"], p["d"][:300]] for p in
                   sorted(ps, key=lambda p: p["dt"], reverse=True)], f, ensure_ascii=False, separators=(",", ":"))
    print(f"mapa: {total} pedidos, {saida['noMapa']} no mapa, {len(voltam)} problemas que voltam")


if __name__ == "__main__":
    main()
