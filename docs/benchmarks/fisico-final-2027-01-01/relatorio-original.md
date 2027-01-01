# Medição física

> Servidor físico, com câmeras, vídeo e pagamentos sintéticos. Não substitui a validação com câmeras, R2, pagamento e iPhone reais. Os 50 Mbps são hipótese.

Navegadores: Chromium 143.0.7499.4 em outra máquina (8 núcleos), 161 Mbps e 14 ms pelo túnel antes do teste.

## Pontos de atenção

- Nenhum entre as medições concluídas.

## 16 pessoas, cache frio, uma compra a cada 25 s (validação rápida)

| Medida | homologada (1 rodada(s)) | atual (1 rodada(s)) |
|---|---:|---:|
| **Concluíram a visita, por rodada** | 16 de 16 | 16 de 16 |
| Pessoas com alguma falha | 0 | 0 |
| Erros por operação | 0 | 0 |
| Respostas 429 e 5xx do servidor | miniatura 503: 1, pedido 429: 3, pedido 503: 79 | miniatura 503: 1, pedido 429: 2, pedido 503: 108 |
| Cache observado | frio (63 de 63 gerados na hora) | frio (70 de 64 gerados na hora) |
| Cancelados pela página / pedidos de novo depois de recebidos | 4 / 0 | 2 / 0 |
| Duração da rodada (min) | 4,7 | 4,8 |
| Abertura do player (s) p50 / p95 / p99 | 13,9 / 24,7 / 24,7 | 18,9 / 23,7 / 23,7 |
| Salto na barra (s) | 25,6 / 34,1 / 40,1 | 31,5 / 41,7 / 42,9 |
| Alça solta → imagem do ponto, ajuste (s) | 18,6 / 36,8 / 36,8 | 25,5 / 39,4 / 48,4 |
| Alça solta → imagem do ponto, arraste rápido (s) | 19,4 / 37,4 / 46,6 | 11,3 / 41,2 / 44,7 |
| Bloco pronto depois do pedido (s) | 16,4 / 28,9 / 30,7 | 19,5 / 33,6 / 35,3 |
| Fila do bloco no servidor, pior p95 (s) | 23,1 | 27,5 |
| Codificação do bloco, média / pior p95 (s) | 7,0 / 8,2 | 6,7 / 8,5 |
| Transferência do bloco, média / pior p95 (s) | 6,1 / 6,2 | 5,0 / 5,0 |
| Travadas: pessoas / vezes / segundos | 0 / 0 / 0,0 | 0 / 0 / 0,0 |
| Compras entregues / pedidas | 10 / 10 | 10 / 10 |
| Compra: paga → pronta (s) | 11,7 / 13,8 / 13,8 | 8,6 / 8,7 / 8,7 |
| Compra: pronta → baixada, média (s) | 32,3 | 19,3 |
| Exportações por minuto | 2,1 | 2,1 |
| CPU da máquina, média / máxima (%) | 82 / 96 | 83 / 96 |
| CPU do produto por vídeo gerado (s) | 21,5 | 20,2 |
| Motor de vídeo da GPU, média / máximo (%) | 20 / 47 | 20 / 51 |
| GPU refeita na CPU | 0 | 0 |
| Temperatura, média / máxima (°C) | 74 / 79 | 72 / 78 |
| Reduzida por calor (ms) | 1 | 2 |
| Memória da máquina, média / máxima (MiB) | 2072 / 2223 | 2069 / 2227 |
| Mínimo de câmeras gravando | 4 | 4 |
| Banda de vídeo, média / pior 5 s (Mbps) | 14,0 / 20,5 | 13,6 / 27,1 |
| CPU do próprio teste no servidor (% da máquina) | 6 | 6 |
| Navegadores no servidor | 0 | 0 |
| Atraso do navegador, pior p95 (ms) | 0 | 1 |

## Recuperação após sobrecarga

- **atual**: 15 de 16 concluíram; 15 de 15 compras entregues; 6 erro(s).
  - Filas vazias 0 s depois da última pessoa; pedidos ainda abertos no fim: 0.
  - Preparo retomado após 7 s; 22 blocos (recentes e de 48 h) nos 120 s seguintes.
  - Segunda prévia no fim: disponível.
  - Memória da API (MiB): 56 antes, 68 no máximo, 67 → 68 no período calmo.
  - Mínimo de câmeras gravando: 4.
  - visitante 0: a alça (end, alca, normal) não mostrou 887 s em 60 s; vídeo em transferência
  - visitante 2: a alça (end, alca, normal) não mostrou 887 s em 60 s; bloco pedido e ainda sem resposta
  - visitante 3: a alça (end, alca, normal) não mostrou 887 s em 60 s; bloco pedido e ainda sem resposta
  - visitante 4: a alça (end, alca, normal) não mostrou 677 s em 60 s; vídeo em transferência
  - visitante 6: a alça (end, alca, normal) não mostrou 677 s em 60 s; vídeo em transferência
  - visitante 11: TimeoutError: Page.wait_for_function: Timeout 90000ms exceeded.

## Banda

API real, clientes nesta máquina, R2 simulado sem rede. Mede os limites da aplicação, não o link. Os 50 Mbps são hipótese.

Compra baixada sozinha com outras duas: 18,6 s.

| Cenário | Limite | Total (Mbps) | Por cliente (Mbps) | Justiça (1 = igual) | Primeiro byte p50 / p95 (s) | Recusas 503 | Prévia inteira p50 (s) | Compra inteira p50 (s) | Como esperado |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 8 prévias e 3 compras, R2 parado | até 36 Mbps | 36,0 | 2,97 a 4,08 | 0,98 | 0,18 / 0,19 | 0 | 5,0 | 45,1 | sim |
| 8 prévias e 3 compras, R2 enviando | até 28 Mbps | 28,0 | 2,52 a 2,59 | 1,0 | 0,18 / 0,21 | 0 | 5,9 | 70,8 | sim |
| 16 pessoas para 8 vagas de prévia | até 28 Mbps | 23,7 | 1,18 a 1,78 | 0,96 | 0,19 / 1,19 | 24 | 5,0 | — | sim |
| Uma pessoa com 7 fluxos e 3 com um | até 28 Mbps e pelo menos 1,5 para cada um dos 3 | 14,8 | 2,96 a 5,93 | 0,89 | 0,18 / 2,12 | 15 | 5,0 | — | sim |
| Uma pessoa com 7 fluxos e 3 com um, mesmo Wi-Fi | até 28 Mbps e pelo menos 1,5 para cada um dos 3 | 14,8 | 2,96 a 5,91 | 0,89 | 0,19 / 2,15 | 15 | 5,0 | — | sim |
| Uma pessoa com 12 fluxos e 3 com um | até 28 Mbps e pelo menos 1,5 para cada um dos 3 | 14,8 | 2,96 a 5,93 | 0,89 | 0,19 / 2,12 | 30 | 5,0 | — | sim |
| Uma pessoa com 12 fluxos e 3 com um, mesmo Wi-Fi | até 28 Mbps e pelo menos 1,5 para cada um dos 3 | 14,8 | 2,96 a 5,93 | 0,89 | 0,18 / 2,04 | 30 | 5,0 | — | sim |

Não medido nesta execução: 8 pessoas, cache frio, 30 compras por hora; 16 pessoas, cache frio, 30 compras por hora; 16 pessoas, cache parcial, 30 compras por hora; 16 pessoas, tudo preparado, 30 compras por hora; 16 pessoas, cache frio, 8 compras por minuto; Capacidade por operação; Preparo das 48 h; R2 real.

## Etapas

| etapa | resultado | segundos |
|---|---|---|
| compras-r1 | OK | 741 |
| banda | OK | 372 |
| recuperacao | REVISAR (1) | 550 |

## Serviços da arena

| serviço | antes | depois |
|---|---|---|
| arena-api | ativo | ativo |
| arena-admin | ativo | ativo |
| arena-recorder | inativo | inativo |
| arena-maintenance | ativo | ativo |

## Limitações da metodologia

- Os blocos "preparados" são cópias de duas codificações reais, porque todo minuto sintético é o mesmo vídeo. As miniaturas continuam sendo geradas.
- As páginas chegam ao servidor pelo túnel SSH, na rede local: a banda medida é a que a aplicação libera, não a do link da internet.
- O programa que comanda os navegadores e o túnel usa parte da CPU do servidor; a linha "CPU do próprio teste" mostra quanto (sem o serviço de SSH).
- As compras têm horário fixo, igual nas duas versões, e são baixadas dentro do servidor. No cenário extremo não são baixadas: só o processamento é medido, e a banda tem etapa própria.
- O roteiro das pessoas é fixo, mas uma versão pode pedir blocos diferentes para o mesmo gesto. Isso faz parte do que mudou.
- Sem R2: nas cargas, os vídeos usam 28 Mbps, o caso em que o R2 está enviando.
