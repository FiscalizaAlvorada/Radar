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
