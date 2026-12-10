# Radar da Câmara de Alvorada

Site que mostra, só com dados oficiais da Câmara Municipal de Alvorada (RS),
a presença, os votos e as propostas de cada vereador.

## Como funciona
- `coletar.py` busca os dados na API pública do portal legislativo da Câmara
  (https://cmalvorada.cittatec.com.br) e grava `dados/bruto.json`.
  Se a coleta vier incompleta ou estranha, ele não grava nada.
- `gerar.py` transforma `dados/bruto.json` nos arquivos que o site lê (`site/dados/`).
- `site/index.html` é o site.
- `.github/workflows/atualizar.yml` é o robô: todo dia de madrugada coleta,
  gera e publica no GitHub Pages. Se a coleta falhar, publica a última versão boa.

## Rodar no seu computador
    python coletar.py
    python gerar.py
    cd site && python -m http.server

Baseado no manual "Como criar o Radar da sua cidade" (radarptlandia.org).

## Gastos (atualização mensal, feita por você)
O Portal da Transparência da Câmara bloqueia robôs, então os gastos não são
coletados automaticamente. Uma vez por mês, depois que a folha do mês é publicada:

1. No Portal da Transparência (camaraalvorada.atende.net), abra cada tabela,
   escolha o mês ou o ano e clique em Consultar:
   - Pessoal > Funcionário x Lotação (mês mais recente)
   - Pessoal > Relação Funcionário x Pagamentos (mesmo mês)
   - Despesas > Despesas com Diárias (ano atual)
2. Exporte cada uma em .xls (ícone no rodapé da tabela).
3. No GitHub, abra a pasta `gastos/`, clique em Add file > Upload files e
   envie os três arquivos. O nome não importa: o robô reconhece cada planilha
   pelo título dentro dela e usa sempre o mês mais recente.
   Para não acumular, apague as planilhas de lotação e folha dos meses antigos.
4. O robô gera a parte de gastos e republica o site sozinho.

## Mapa de pedidos por bairro
- `gerar_mapa.py` lê os pedidos de providência da coleta diária e liga cada um a
  rua, bairro e tema, pelo texto do pedido (regras no começo do arquivo).
- `dados/mapa-alvorada.json` tem os contornos de Alvorada e dos bairros, tirados
  do OpenStreetMap (© colaboradores do OpenStreetMap, licença ODbL). É fixo:
  só precisa mudar se alguém melhorar os contornos no OpenStreetMap.
- Bairro novo que apareça nos pedidos e não esteja na lista BAIRROS do
  `gerar_mapa.py` fica como "sem bairro identificado" até ser incluído.
