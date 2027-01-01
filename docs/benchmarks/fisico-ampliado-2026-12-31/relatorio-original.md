# Bateria física

> Servidor físico, com câmeras, vídeo e pagamentos sintéticos. Não substitui a validação com câmeras, R2, pagamento e iPhone reais. Os 50 Mbps são hipótese.

Navegadores: Chromium 143.0.7499.4 em outra máquina (8 núcleos), 153 Mbps e 14 ms pelo túnel antes do teste.

## Pontos de atenção

- 16 pessoas, tudo preparado, 30 compras por hora, anterior, 1ª rodada: ainda houve geração de blocos; esta rodada NÃO vale como totalmente preparada.
- 16 pessoas, tudo preparado, 30 compras por hora, anterior, 2ª rodada: ainda houve geração de blocos; esta rodada NÃO vale como totalmente preparada.

## 8 pessoas, cache frio, 30 compras por hora (controle)

| Medida | anterior (2 rodada(s)) | final (2 rodada(s)) |
|---|---:|---:|
| **Concluíram a visita, por rodada** | 8 de 8 · 8 de 8 | 8 de 8 · 8 de 8 |
| Pessoas com alguma falha | 0 · 0 | 0 · 0 |
| Erros por operação | 0 | 0 |
| Respostas 429 e 5xx do servidor | pedido 429: 6 | 0 |
| Cache observado | frio (43 de 41 gerados na hora) · frio (43 de 40 gerados na hora) | frio (40 de 40 gerados na hora) · frio (40 de 40 gerados na hora) |
| Cancelados pela página / pedidos de novo depois de recebidos | 12 / 0 | 0 / 0 |
| Duração da rodada (min) | 3,3 · 3,3 | 2,9 · 3,0 |
| Abertura do player (s) p50 / p95 / p99 | 21,2 / 22,3 / 22,3 | 15,6 / 24,4 / 24,4 |
| Salto na barra (s) | 12,3 / 16,7 / 17,0 | 13,7 / 17,3 / 17,6 |
| Alça solta → imagem do ponto, ajuste (s) | 0,1 / 0,1 / 0,1 | 0,1 / 0,1 / 0,1 |
| Alça solta → imagem do ponto, arraste rápido (s) | 10,6 / 19,9 / 20,0 | 10,9 / 19,0 / 19,1 |
| Bloco pronto depois do pedido (s) | 9,9 / 15,0 / 16,3 | 7,8 / 12,9 / 16,7 |
| Fila do bloco no servidor, pior p95 (s) | 14,2 | 11,4 |
| Codificação do bloco, média / pior p95 (s) | 4,2 / 5,0 | 6,4 / 8,2 |
| Transferência do bloco, média / pior p95 (s) | 5,2 / 5,7 | 6,0 / 6,2 |
| Travadas: pessoas / vezes / segundos | 0 / 0 / 0,0 | 0 / 0 / 0,0 |
| Compras entregues / pedidas | 6 / 6 | 6 / 6 |
| Compra: paga → pronta (s) | 8,1 / 8,2 / 8,2 | 8,6 / 8,7 / 8,7 |
| Compra: pronta → baixada, média (s) | 22,2 | 31,7 |
| Exportações por minuto | 0,9 | 1,0 |
| CPU da máquina, média / máxima (%) | 56 / 91 | 62 / 95 |
| CPU do produto por vídeo gerado (s) | 17,5 | 19,3 |
| Motor de vídeo da GPU, média / máximo (%) | 12 / 49 | 14 / 50 |
| GPU refeita na CPU | 0 | 0 |
| Temperatura, média / máxima (°C) | 73 / 93 | 74 / 93 |
| Reduzida por calor (ms) | 97 | 54 |
| Memória da máquina, média / máxima (MiB) | 1936 / 2119 | 1980 / 2229 |
| Mínimo de câmeras gravando | 4 | 4 |
| Banda de vídeo, média / pior 5 s (Mbps) | 8,1 / 22,6 | 9,0 / 15,7 |
| CPU do próprio teste no servidor (% da máquina) | 4 | 3 |
| Navegadores no servidor | 0 | 0 |
| Atraso do navegador, pior p95 (ms) | 0 | 0 |

## 16 pessoas, cache frio, 30 compras por hora

| Medida | anterior (3 rodada(s)) | final (2 rodada(s)) |
|---|---:|---:|
| **Concluíram a visita, por rodada** | 16 de 16 · 16 de 16 · 16 de 16 | 16 de 16 · 16 de 16 |
| Pessoas com alguma falha | 3 · 0 · 3 | 0 · 0 |
| Erros por operação | alça: 6 | 0 |
| Respostas 429 e 5xx do servidor | pedido 429: 6, pedido 503: 275, previa 503: 19 | miniatura 503: 2, pedido 429: 8, pedido 503: 135 |
| Cache observado | frio (70 de 70 gerados na hora) · frio (66 de 66 gerados na hora) · frio (69 de 69 gerados na hora) | frio (66 de 66 gerados na hora) · frio (70 de 70 gerados na hora) |
| Cancelados pela página / pedidos de novo depois de recebidos | 14 / 0 | 11 / 0 |
| Duração da rodada (min) | 5,1 · 4,8 · 5,0 | 4,5 · 4,8 |
| Abertura do player (s) p50 / p95 / p99 | 21,4 / 34,0 / 40,9 | 13,5 / 24,1 / 24,2 |
| Salto na barra (s) | 25,0 / 49,2 / 63,4 | 23,8 / 33,2 / 36,7 |
| Alça solta → imagem do ponto, ajuste (s) | 5,7 / 45,1 / 48,1 | 19,1 / 37,6 / 39,2 |
| Alça solta → imagem do ponto, arraste rápido (s) | 5,7 / 39,6 / 43,4 | 6,3 / 33,5 / 39,9 |
| Bloco pronto depois do pedido (s) | 20,1 / 33,3 / 37,5 | 14,6 / 26,9 / 32,9 |
| Fila do bloco no servidor, pior p95 (s) | 31,8 | 23,7 |
| Codificação do bloco, média / pior p95 (s) | 4,2 / 5,1 | 7,1 / 8,4 |
| Transferência do bloco, média / pior p95 (s) | 5,2 / 5,7 | 6,1 / 6,2 |
| Travadas: pessoas / vezes / segundos | 1 / 1 / 7,0 | 3 / 3 / 17,4 |
| Compras entregues / pedidas | 9 / 9 | 6 / 6 |
| Compra: paga → pronta (s) | 8,6 / 8,7 / 8,7 | 10,2 / 13,2 / 13,2 |
| Compra: pronta → baixada, média (s) | 22,2 | 32,0 |
| Exportações por minuto | 0,6 | 0,6 |
| CPU da máquina, média / máxima (%) | 63 / 94 | 81 / 97 |
| CPU do produto por vídeo gerado (s) | 18,4 | 21,5 |
| Motor de vídeo da GPU, média / máximo (%) | 12 / 48 | 15 / 48 |
| GPU refeita na CPU | 0 | 0 |
| Temperatura, média / máxima (°C) | 72 / 95 | 71 / 87 |
| Reduzida por calor (ms) | 17 | 2 |
| Memória da máquina, média / máxima (MiB) | 1963 / 2218 | 2051 / 2251 |
| Mínimo de câmeras gravando | 4 | 4 |
| Banda de vídeo, média / pior 5 s (Mbps) | 8,4 / 29,3 | 9,5 / 21,0 |
| CPU do próprio teste no servidor (% da máquina) | 5 | 6 |
| Navegadores no servidor | 0 | 0 |
| Atraso do navegador, pior p95 (ms) | 1 | 1 |

- anterior, 1ª: visitante 6: a alça (end, rapida, intenso) não mostrou 1117 s em 60 s; entre duas tentativas
- anterior, 1ª: visitante 11: a alça (end, alca, normal) não mostrou 291 s em 60 s; entre duas tentativas
- anterior, 1ª: visitante 13: a alça (end, alca, normal) não mostrou 291 s em 60 s; vídeo em transferência
- anterior, 3ª: visitante 7: a alça (end, rapida, intenso) não mostrou 409 s em 60 s; vídeo em transferência
- anterior, 3ª: visitante 10: a alça (end, alca, normal) não mostrou 335 s em 60 s; bloco pedido e ainda sem resposta
- anterior, 3ª: visitante 12: a alça (end, alca, normal) não mostrou 291 s em 60 s; entre duas tentativas

## 16 pessoas, cache parcial, 30 compras por hora (comercial)

| Medida | anterior (2 rodada(s)) | final (2 rodada(s)) |
|---|---:|---:|
| **Concluíram a visita, por rodada** | 16 de 16 · 16 de 16 | 16 de 16 · 16 de 16 |
| Pessoas com alguma falha | 0 · 0 | 0 · 0 |
| Erros por operação | 0 | 0 |
| Respostas 429 e 5xx do servidor | miniatura 503: 13, pedido 503: 29, previa 503: 36 | miniatura 503: 10, previa 503: 10 |
| Cache observado | parcialmente preparado (36 de 70 gerados na hora) · parcialmente preparado (38 de 72 gerados na hora) | parcialmente preparado (36 de 76 gerados na hora) · parcialmente preparado (36 de 76 gerados na hora) |
| Cancelados pela página / pedidos de novo depois de recebidos | 0 / 0 | 0 / 0 |
| Duração da rodada (min) | 3,1 · 3,2 | 3,0 · 3,0 |
| Abertura do player (s) p50 / p95 / p99 | 20,4 / 25,3 / 25,7 | 8,0 / 17,3 / 17,5 |
| Salto na barra (s) | 14,0 / 31,9 / 37,4 | 9,0 / 23,5 / 26,0 |
| Alça solta → imagem do ponto, ajuste (s) | 0,0 / 10,2 / 44,5 | 0,0 / 9,4 / 10,7 |
| Alça solta → imagem do ponto, arraste rápido (s) | 5,7 / 24,3 / 27,8 | 6,1 / 24,4 / 26,8 |
| Bloco pronto depois do pedido (s) | 0,1 / 22,5 / 28,4 | 0,1 / 18,2 / 23,0 |
| Fila do bloco no servidor, pior p95 (s) | 21,7 | 15,9 |
| Codificação do bloco, média / pior p95 (s) | 4,2 / 5,8 | 7,1 / 9,2 |
| Transferência do bloco, média / pior p95 (s) | 5,2 / 5,7 | 6,3 / 8,8 |
| Travadas: pessoas / vezes / segundos | 0 / 0 / 0,0 | 0 / 0 / 0,0 |
| Compras entregues / pedidas | 6 / 6 | 6 / 6 |
| Compra: paga → pronta (s) | 7,1 / 9,2 / 9,2 | 7,1 / 8,7 / 8,7 |
| Compra: pronta → baixada, média (s) | 22,2 | 32,4 |
| Exportações por minuto | 1,0 | 1,0 |
| CPU da máquina, média / máxima (%) | 54 / 95 | 63 / 96 |
| CPU do produto por vídeo gerado (s) | 17,9 | 21,2 |
| Motor de vídeo da GPU, média / máximo (%) | 11 / 50 | 13 / 49 |
| GPU refeita na CPU | 0 | 0 |
| Temperatura, média / máxima (°C) | 72 / 87 | 73 / 95 |
| Reduzida por calor (ms) | 78 | 106 |
| Memória da máquina, média / máxima (MiB) | 1950 / 2225 | 2007 / 2222 |
| Mínimo de câmeras gravando | 4 | 4 |
| Banda de vídeo, média / pior 5 s (Mbps) | 12,2 / 29,3 | 13,9 / 24,6 |
| CPU do próprio teste no servidor (% da máquina) | 5 | 5 |
| Navegadores no servidor | 0 | 0 |
| Atraso do navegador, pior p95 (ms) | 1 | 1 |

## 16 pessoas, tudo preparado, 30 compras por hora

| Medida | anterior (2 rodada(s)) | final (2 rodada(s)) |
|---|---:|---:|
| **Concluíram a visita, por rodada** | 16 de 16 · 16 de 16 | 16 de 16 · 16 de 16 |
| Pessoas com alguma falha | 0 · 0 | 0 · 0 |
| Erros por operação | 0 | 0 |
| Respostas 429 e 5xx do servidor | previa 503: 95 | previa 503: 45 |
| Cache observado | parcialmente preparado (8 de 68 gerados na hora) · parcialmente preparado (8 de 68 gerados na hora) | totalmente preparado (0 de 66 gerados na hora) · totalmente preparado (0 de 68 gerados na hora) |
| Cancelados pela página / pedidos de novo depois de recebidos | 0 / 0 | 0 / 0 |
| Duração da rodada (min) | 2,1 · 2,0 | 2,0 · 2,3 |
| Abertura do player (s) p50 / p95 / p99 | 12,0 / 32,1 / 42,5 | 7,9 / 17,5 / 41,6 |
| Salto na barra (s) | 5,8 / 15,5 / 29,7 | 6,3 / 17,9 / 30,7 |
| Alça solta → imagem do ponto, ajuste (s) | 0,0 / 5,6 / 14,1 | 0,0 / 11,1 / 12,5 |
| Alça solta → imagem do ponto, arraste rápido (s) | 5,7 / 11,5 / 12,6 | 6,0 / 9,5 / 17,5 |
| Bloco pronto depois do pedido (s) | 0,0 / 5,2 / 10,5 | 0,0 / 0,1 / 0,1 |
| Fila do bloco no servidor, pior p95 (s) | 4,1 | 0,0 |
| Codificação do bloco, média / pior p95 (s) | 3,2 / 3,4 | — / — |
| Transferência do bloco, média / pior p95 (s) | 5,2 / 5,7 | 6,8 / 9,7 |
| Travadas: pessoas / vezes / segundos | 0 / 0 / 0,0 | 0 / 0 / 0,0 |
| Compras entregues / pedidas | 4 / 4 | 4 / 4 |
| Compra: paga → pronta (s) | 7,1 / 7,1 / 7,1 | 7,1 / 7,1 / 7,1 |
| Compra: pronta → baixada, média (s) | 22,1 | 32,3 |
| Exportações por minuto | 1,0 | 0,9 |
| CPU da máquina, média / máxima (%) | 42 / 91 | 34 / 81 |
| CPU do produto por vídeo gerado (s) | 19,1 | 20,3 |
| Motor de vídeo da GPU, média / máximo (%) | 8 / 50 | 9 / 49 |
| GPU refeita na CPU | 0 | 0 |
| Temperatura, média / máxima (°C) | 66 / 89 | 68 / 93 |
| Reduzida por calor (ms) | 38 | 87 |
| Memória da máquina, média / máxima (MiB) | 1931 / 2139 | 1925 / 2166 |
| Mínimo de câmeras gravando | 4 | 4 |
| Banda de vídeo, média / pior 5 s (Mbps) | 15,9 / 29,1 | 15,6 / 25,0 |
| CPU do próprio teste no servidor (% da máquina) | 6 | 5 |
| Navegadores no servidor | 0 | 0 |
| Atraso do navegador, pior p95 (ms) | 1 | 1 |

## 16 pessoas, cache frio, 8 compras por minuto (extremo)

| Medida | anterior (2 rodada(s)) | final (2 rodada(s)) |
|---|---:|---:|
| **Concluíram a visita, por rodada** | 15 de 16 · 15 de 16 | 16 de 16 · 16 de 16 |
| Pessoas com alguma falha | 6 · 10 | 0 · 7 |
| Erros por operação | alça: 14, visita: 2 | alça: 7 |
| Respostas 429 e 5xx do servidor | pedido 429: 4, pedido 503: 310, previa 503: 4 | miniatura 503: 3, pedido 503: 289 |
| Cache observado | frio (70 de 70 gerados na hora) · frio (68 de 67 gerados na hora) | frio (63 de 63 gerados na hora) · frio (63 de 63 gerados na hora) |
| Cancelados pela página / pedidos de novo depois de recebidos | 8 / 0 | 2 / 0 |
| Duração da rodada (min) | 6,7 · 6,7 | 6,4 · 6,3 |
| Abertura do player (s) p50 / p95 / p99 | 24,3 / 31,7 / 36,5 | 13,5 / 23,5 / 23,7 |
| Salto na barra (s) | 40,3 / 76,8 / 84,6 | 49,0 / 62,4 / 69,6 |
| Alça solta → imagem do ponto, ajuste (s) | 0,1 / 55,9 / 56,8 | 0,1 / 54,5 / 58,7 |
| Alça solta → imagem do ponto, arraste rápido (s) | 0,1 / 53,8 / 59,0 | 0,1 / 56,3 / 59,3 |
| Bloco pronto depois do pedido (s) | 26,0 / 49,7 / 56,3 | 23,9 / 50,6 / 54,2 |
| Fila do bloco no servidor, pior p95 (s) | 46,1 | 47,0 |
| Codificação do bloco, média / pior p95 (s) | 5,3 / 7,5 | 6,7 / 7,8 |
| Transferência do bloco, média / pior p95 (s) | 5,1 / 5,7 | 6,0 / 6,1 |
| Travadas: pessoas / vezes / segundos | 0 / 0 / 0,0 | 0 / 0 / 0,0 |
| Compras entregues / pedidas | 80 / 80 | 80 / 80 |
| Compra: paga → pronta (s) | 9,7 / 11,2 / 11,7 | 10,1 / 12,7 / 14,2 |
| Compra: pronta → baixada, média (s) | — | — |
| Exportações por minuto | 6,0 | 6,3 |
| CPU da máquina, média / máxima (%) | 72 / 93 | 77 / 95 |
| CPU do produto por vídeo gerado (s) | 18,5 | 19,8 |
| Motor de vídeo da GPU, média / máximo (%) | 31 / 75 | 33 / 84 |
| GPU refeita na CPU | 0 | 0 |
| Temperatura, média / máxima (°C) | 69 / 79 | 69 / 85 |
| Reduzida por calor (ms) | 0 | 4 |
| Memória da máquina, média / máxima (MiB) | 2079 / 2314 | 2093 / 2318 |
| Mínimo de câmeras gravando | 4 | 4 |
| Banda de vídeo, média / pior 5 s (Mbps) | 4,8 / 21,1 | 5,5 / 16,3 |
| CPU do próprio teste no servidor (% da máquina) | 5 | 5 |
| Navegadores no servidor | 0 | 0 |
| Atraso do navegador, pior p95 (ms) | 0 | 0 |

- anterior, 1ª: visitante 3: a alça (end, alca, normal) não mostrou 126 s em 60 s; bloco pedido e ainda sem resposta
- anterior, 1ª: visitante 4: a alça (end, alca, normal) não mostrou 111 s em 60 s; vídeo em transferência
- anterior, 1ª: visitante 8: TimeoutError: Page.wait_for_function: Timeout 90000ms exceeded.
- anterior, 1ª: visitante 11: a alça (end, alca, normal) não mostrou 291 s em 60 s; entre duas tentativas
- anterior, 1ª: visitante 12: a alça (end, alca, normal) não mostrou 306 s em 60 s; vídeo em transferência
- anterior, 1ª: visitante 13: a alça (end, alca, normal) não mostrou 291 s em 60 s; entre duas tentativas
- final, 2ª: visitante 0: a alça (end, rapida, intenso) não mostrou 409 s em 60 s; vídeo em transferência
- final, 2ª: visitante 1: a alça (end, rapida, intenso) não mostrou 409 s em 60 s; vídeo em transferência
- final, 2ª: visitante 4: a alça (end, rapida, intenso) não mostrou 409 s em 60 s; vídeo em transferência
- final, 2ª: visitante 8: a alça (end, rapida, intenso) não mostrou 589 s em 60 s; vídeo em transferência
- final, 2ª: visitante 9: a alça (end, rapida, intenso) não mostrou 589 s em 60 s; vídeo em transferência
- final, 2ª: visitante 13: a alça (end, rapida, intenso) não mostrou 589 s em 60 s; vídeo em transferência
- final, 2ª: visitante 14: a alça (end, alca, normal) não mostrou 306 s em 60 s; vídeo em transferência
- anterior, 2ª: visitante 2: a alça (end, rapida, intenso) não mostrou 409 s em 60 s; vídeo em transferência
- anterior, 2ª: visitante 5: a alça (end, rapida, intenso) não mostrou 409 s em 60 s; vídeo em transferência
- anterior, 2ª: visitante 6: a alça (end, rapida, intenso) não mostrou 409 s em 60 s; vídeo em transferência
- anterior, 2ª: visitante 8: a alça (end, rapida, intenso) não mostrou 589 s em 60 s; vídeo em transferência
- anterior, 2ª: visitante 9: a alça (end, alca, normal) não mostrou 291 s em 60 s; entre duas tentativas
- anterior, 2ª: visitante 10: a alça (end, alca, normal) não mostrou 291 s em 60 s; entre duas tentativas
- anterior, 2ª: visitante 11: TimeoutError: Page.wait_for_function: Timeout 90000ms exceeded.
- anterior, 2ª: visitante 12: a alça (end, rapida, intenso) não mostrou 1297 s em 60 s; entre duas tentativas
- anterior, 2ª: visitante 13: a alça (end, alca, normal) não mostrou 291 s em 60 s; bloco pedido e ainda sem resposta
- anterior, 2ª: visitante 15: a alça (end, alca, normal) não mostrou 291 s em 60 s; bloco pedido e ainda sem resposta

## Recuperação após sobrecarga

- **final**: 16 de 16 concluíram; 15 de 15 compras entregues; 1 erro(s).
  - Filas vazias 0 s depois da última pessoa; pedidos ainda abertos no fim: 0.
  - Preparo retomado após — s; 0 blocos nos 120 s seguintes.
  - Segunda prévia no fim: disponível.
  - Memória da API (MiB): 56 antes, 72 no máximo, 71 → 72 no período calmo.
  - Mínimo de câmeras gravando: 4.
  - visitante 4: a alça (end, alca, normal) não mostrou 677 s em 60 s; entre duas tentativas

## Capacidade por operação

Encoder vaapi; 64 na GPU, 0 na CPU, 0 refeitas na CPU. Mediana de 3 rodada(s). Vídeo sintético 1080p30, 4 Mbps, sem gravação nem visitantes ao mesmo tempo.

| Operação | Duração (s) | Menor a maior (s) | CPU gasta por vídeo (s) | Vídeos por minuto | Motor de vídeo (%) | GPU fora do repouso (%) | MHz (núcleo mais rápido) | W | °C máx. | Reduzida por calor (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Prévia, 1ª metade do arquivo | 3,5 | 3,5 a 3,5 | 14,3 | 17,1 | 17 | 87 | 2867 | — | 75 | 0 |
| Prévia, 2ª metade do arquivo | 4,5 | 4,3 a 4,5 | 20,1 | 13,4 | 14 | 71 | 2795 | — | 74 | 0 |
| Prévia que cruza dois arquivos | 5,7 | 5,3 a 5,7 | 19,2 | 10,6 | 13 | 70 | 3026 | — | 79 | 0 |
| Par: as duas metades do arquivo | 8,2 | 7,6 a 8,2 | 10,0 | 14,7 | 17 | 90 | 3213 | — | 78 | 0 |
| Par: blocos que cruzam o arquivo | 8,9 | 8,6 a 8,9 | 11,7 | 13,5 | 16 | 87 | 3196 | — | 82 | 0 |
| 8 prévias, uma por vez | 31,9 | 31,8 a 31,9 | 17,3 | 15,0 | 12 | 71 | 2844 | — | 80 | 0 |
| 8 prévias, duas por vez | 26,6 | 26,6 a 26,6 | 20,7 | 18,1 | 15 | 81 | 2471 | — | 75 | 0 |

### Energia

- driver: intel_pstate
- governor: powersave
- epp: balance_performance
- minimo_mhz: 400
- maximo_mhz: 4400
- maximo_do_processador_mhz: 4400
- pstate: active
- sem_turbo: 0
- perfil_da_plataforma: desconhecido
- limite_long_term_w: 200.0
- limite_short_term_w: 60.0

Quatro quadras gravando fecham 8 blocos de 30 s por minuto: abaixo disso, o preparo antecipado não acompanha.

## Preparo das 48 h

Encoder vaapi. Quatro câmeras sintéticas gravando. Quatro quadras fecham 8 blocos por minuto.

| Medida | um-bloco, 1 prévia | par, 2 adaptativas |
|---|---:|---:|
| Blocos prontos por minuto, três janelas | 12,0 / 12,0 / 12,0 | 9,0 / 15,0 / 12,0 |
| CPU por bloco (s), três janelas | 16,5 / 16,2 / 14,9 | 13,2 / 9,7 / 12,0 |
| Blocos pendentes, início → fim | 469 → 456 | 470 → 455 |
| Atraso do último bloco recente (s) | 119 | 117 |
| CPU da máquina, média / máxima (%) | 43 / 84 | 31 / 58 |
| Motor de vídeo da GPU (%) | 9 | 12 |
| Temperatura máxima (°C) | 99 | 90 |
| Memória usada, máxima (MiB) | 1890 | 1901 |
| Disco, escrita / leitura (MiB/s) | 2,0 / 0,0 | 2,4 / 0,0 |
| Mínimo de câmeras gravando | 4 | 4 |
| Visitante no meio do preparo: bloco pronto em (s) | 3,6 / 4,6 / 3,6 | 3,7 / 4,5 / 3,6 |
| Compra no meio do preparo: paga → pronta (s) | 7,1 / 6,6 / 6,1 | 7,1 / 6,6 / 6,1 |
| 4 pessoas ao mesmo tempo: blocos por minuto | 14,8 / 14,9 / 14,9 | 18,2 / 18,0 / 18,0 |
| … espera mediana (s) | 14,9 / 14,6 / 14,7 | 12,3 / 12,4 / 12,4 |
| … com 2 compras: blocos por minuto | 12,8 | 13,8 |
| … essas compras: paga → pronta (s) | 7,6 / 13,2 | 8,7 / 8,6 |
| Prévias feitas em dupla / vezes que a segunda fechou | 0 / 0 | 27 / 0 |
| Erros | 0 | 0 |

### Projeção (cálculo, não medição)

| | um-bloco, 1 prévia | par, 2 adaptativas |
|---|---:|---:|
| Acompanha as quatro câmeras, sem ninguém no site | sim | sim |
| Folga com as quatro gravando (blocos/min) | 4,0 | 4,0 |
| Atraso recuperado em uma hora sem ninguém, gravando (blocos) | 240 | 240 |
| 48 h inteiras das quatro quadras, sem gravar (h) | 32,0 | 32,0 |

48 h de quatro quadras sem intervalo são 23040 blocos, mais do que a arena grava. Com arquivos reais, que não coincidem com os blocos, o custo por bloco muda.

### Limites

- Armazenamento: limite do preparo de 12 MiB (fora os 512 reservados a pedidos de clientes), ocupou no máximo 10,6: respeitado; o preparo parou.
- Envios ao R2 feitos pelo preparo: 0 (R2 simulado, sem rede).

## Banda

API real, clientes nesta máquina, R2 simulado sem rede. Mede os limites da aplicação, não o link. Os 50 Mbps são hipótese.

Compra baixada sozinha com outras duas: 29,4 s.

| Cenário | Limite | Total (Mbps) | Por cliente (Mbps) | Justiça (1 = igual) | Primeiro byte p50 / p95 (s) | Recusas 503 | Prévia inteira p50 (s) | Compra inteira p50 (s) | Limite respeitado |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| 8 prévias e 3 compras, R2 parado | até 36 Mbps | 35,7 | 2,37 a 5,57 | 0,84 | 0,23 / 0,27 | 0 | 6,2 | 32,9 | sim |
| 8 prévias e 3 compras, R2 enviando | até 28 Mbps | 27,9 | 1,98 a 4,01 | 0,89 | 0,25 / 0,3 | 0 | 7,4 | 45,7 | sim |
| 16 pessoas para 8 vagas de prévia | até 28 Mbps | 19,6 | 0,0 a 2,46 | 0,5 | 0,23 / 0,34 | 24 | 6,0 | — | sim |
| Uma pessoa com 7 fluxos e 3 com um | registro: não há limite por pessoa | 19,6 | 0,0 a 17,18 | 0,32 | 0,22 / 0,33 | 6 | 6,0 | — | sim |
| Uma pessoa com 12 fluxos e 3 com um | registro: não há limite por pessoa | 19,6 | 0,0 a 19,61 | 0,25 | 0,23 / 0,34 | 21 | 6,0 | — | sim |

## Etapas

| etapa | resultado | segundos |
|---|---|---|
| 16-frio-r1 | OK | 755 |
| 16-preparado-r1 | OK | 483 |
| preparo | OK | 1098 |
| 16-extremo-r1 | OK | 952 |
| capacidade | OK | 272 |
| recuperacao | REVISAR (1) | 549 |
| 16-parcial-r1 | REVISAR (1) | 718 |
| banda | OK | 324 |
| 8-frio-r1 | OK | 720 |
| 16-frio-r2 | OK | 755 |
| 16-preparado-r2 | OK | 491 |
| 16-extremo-r2 | OK | 949 |
| 16-parcial-r2 | OK | 731 |
| 16-frio-r3 | REVISAR (1) | 381 |
| 8-frio-r2 | OK | 730 |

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
