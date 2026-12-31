# Gravações por idade

Executado em 2026-12-31T01:41:22+00:00 · 4 núcleos, encoder cpu · R2 simulado na própria máquina.

> Vídeo e pagamentos sintéticos, clientes HTTP. Medido em nuvem com 4 núcleos, sem GPU, dividindo a máquina com os navegadores: validação preliminar de software.

Tempos em segundos, p50 / p95, do pedido até o primeiro bloco inteiro (quando o player mostra a imagem). “Nada preparado”: ninguém pediu o trecho antes. “Repetido”: mesmo pedido logo depois. Entre 6 e 23 horas, a produção costuma estar no segundo caso, porque o servidor prepara os blocos ao gravar.

| Idade | Pessoas | Trechos | Estado | Primeiro bloco | Miniaturas | Blocos gerados | Tiras geradas | Envios ao R2 | Lidos do R2 / do servidor | Esperas pedidas | CPU (%) | Exportação ao mesmo tempo (s) |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6 h | 1 | 1 | nada preparado | 8,5 / 8,5 | 0,5 / 0,5 | 1 | 1 | 1 | 1 / 0 | 0 | 26 | — |
| 6 h | 1 | 1 | repetido | 0,0 / 0,0 | 0,0 / 0,0 | 0 | 0 | 0 | 1 / 0 | 0 | — | — |
| 6 h | 4 | 1 | nada preparado | 11,6 / 11,6 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 3 | 0 | 30 | — |
| 6 h | 4 | 1 | repetido | 0,1 / 0,1 | 0,1 / 0,1 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 6 h | 4 | 4 | nada preparado | 18,9 / 23,9 | 0,0 / 0,7 | 4 | 1 | 4 | 1 / 3 | 0 | 49 | — |
| 6 h | 4 | 4 | repetido | 0,1 / 6,9 | 0,0 / 0,0 | 0 | 0 | 1 | 3 / 1 | 0 | 2 | — |
| 6 h | 8 | 1 | nada preparado | 10,8 / 10,8 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 7 | 0 | 25 | — |
| 6 h | 8 | 1 | repetido | 0,2 / 0,2 | 0,1 / 0,1 | 0 | 0 | 0 | 8 / 0 | 0 | — | — |
| 6 h | 8 | 8 | nada preparado | 30,0 / 42,4 | 0,0 / 0,9 | 8 | 2 | 7 | 1 / 7 | 0 | 58 | — |
| 6 h | 8 | 8 | repetido | 0,2 / 7,0 | 0,1 / 0,1 | 0 | 0 | 1 | 7 / 1 | 0 | 2 | — |
| 6 h | 16 | 1 | nada preparado | 11,8 / 12,0 | 0,0 / 0,0 | 1 | 0 | 1 | 8 / 8 | 13 | 30 | — |
| 6 h | 16 | 1 | repetido | 0,3 / 5,8 | 0,1 / 0,1 | 0 | 0 | 0 | 16 / 0 | 5 · falhas: {'miniaturas HTTP 503': 1} | 4 | — |
| 6 h | 16 | 16 | nada preparado | 41,1 / 59,5 | 0,0 / 0,9 | 12 | 4 | 11 | 4 / 8 | 23 · falhas: {'bloco HTTP 503': 4} | 66 | 13,9 |
| 6 h | 16 | 16 | repetido | 0,2 / 28,5 | 0,1 / 0,1 | 4 | 0 | 5 | 11 / 5 | 6 · falhas: {'miniaturas HTTP 503': 1} | 41 | — |
| 23 h | 1 | 1 | nada preparado | 8,3 / 8,3 | 0,5 / 0,5 | 1 | 1 | 2 | 1 / 0 | 0 | 25 | — |
| 23 h | 1 | 1 | repetido | 0,0 / 0,0 | 0,0 / 0,0 | 0 | 0 | 0 | 1 / 0 | 0 | — | — |
| 23 h | 4 | 1 | nada preparado | 11,6 / 11,6 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 3 | 0 | 30 | — |
| 23 h | 4 | 1 | repetido | 0,1 / 0,1 | 0,0 / 0,0 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 23 h | 4 | 4 | nada preparado | 19,1 / 24,0 | 0,0 / 0,8 | 4 | 1 | 4 | 3 / 1 | 0 | 49 | — |
| 23 h | 4 | 4 | repetido | 0,1 / 0,1 | 0,1 / 0,1 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 23 h | 8 | 1 | nada preparado | 10,3 / 10,4 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 7 | 0 | 23 | — |
| 23 h | 8 | 1 | repetido | 0,2 / 0,2 | 0,1 / 0,1 | 0 | 0 | 0 | 8 / 0 | 0 | — | — |
| 23 h | 8 | 8 | nada preparado | 26,2 / 38,1 | 0,0 / 0,7 | 8 | 2 | 6 | 1 / 7 | 0 | 56 | — |
| 23 h | 8 | 8 | repetido | 0,2 / 7,0 | 0,1 / 0,1 | 0 | 0 | 1 | 6 / 2 | 0 | 2 | — |
| 23 h | 16 | 1 | nada preparado | 11,2 / 12,6 | 0,0 / 0,0 | 1 | 0 | 2 | 8 / 8 | 13 | 26 | — |
| 23 h | 16 | 1 | repetido | 0,2 / 5,9 | 0,1 / 0,1 | 0 | 0 | 0 | 16 / 0 | 6 · falhas: {'miniaturas HTTP 503': 1} | 3 | — |
| 23 h | 16 | 16 | nada preparado | 41,1 / 64,7 | 0,0 / 1,3 | 14 | 4 | 12 | 4 / 10 | 20 · falhas: {'bloco HTTP 503': 2} | 67 | 13,0 |
| 23 h | 16 | 16 | repetido | 0,2 / 15,6 | 0,1 / 0,1 | 2 | 0 | 3 | 12 / 4 | 5 · falhas: {'miniaturas HTTP 503': 1} | 27 | — |
| 25 h | 1 | 1 | nada preparado | 10,1 / 10,1 | 0,5 / 0,5 | 1 | 1 | 2 | 0 / 1 | 0 | 23 | — |
| 25 h | 1 | 1 | repetido | 0,5 / 0,5 | 0,0 / 0,0 | 0 | 0 | 1 | 1 / 0 | 0 | — | — |
| 25 h | 4 | 1 | nada preparado | 11,3 / 11,4 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 3 | 0 | 29 | — |
| 25 h | 4 | 1 | repetido | 0,1 / 0,1 | 0,0 / 0,0 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 25 h | 4 | 4 | nada preparado | 18,1 / 22,9 | 0,0 / 0,7 | 4 | 1 | 3 | 1 / 3 | 0 | 48 | — |
| 25 h | 4 | 4 | repetido | 0,1 / 0,7 | 0,0 / 0,0 | 0 | 0 | 1 | 4 / 0 | 0 | — | — |
| 25 h | 8 | 1 | nada preparado | 10,7 / 10,7 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 7 | 0 | 25 | — |
| 25 h | 8 | 1 | repetido | 0,2 / 0,2 | 0,1 / 0,1 | 0 | 0 | 0 | 8 / 0 | 0 | — | — |
| 25 h | 8 | 8 | nada preparado | 28,7 / 40,1 | 0,0 / 0,8 | 8 | 2 | 6 | 2 / 6 | 0 | 57 | — |
| 25 h | 8 | 8 | repetido | 0,2 / 5,5 | 0,1 / 0,1 | 0 | 0 | 2 | 8 / 0 | 0 | 2 | — |
| 25 h | 16 | 1 | nada preparado | 11,7 / 12,6 | 0,0 / 0,0 | 1 | 0 | 1 | 8 / 8 | 13 | 28 | — |
| 25 h | 16 | 1 | repetido | 0,3 / 5,8 | 0,1 / 0,1 | 0 | 0 | 0 | 16 / 0 | 6 | 3 | — |
| 25 h | 16 | 16 | nada preparado | 39,5 / 57,6 | 0,0 / 1,6 | 13 | 4 | 10 | 5 / 8 | 21 · falhas: {'bloco HTTP 503': 3} | 68 | 13,8 |
| 25 h | 16 | 16 | repetido | 5,5 / 24,9 | 0,1 / 0,2 | 3 | 0 | 5 | 11 / 5 | 6 | 36 | — |
| 36 h | 1 | 1 | nada preparado | 9,9 / 9,9 | 0,5 / 0,5 | 1 | 1 | 3 | 0 / 1 | 0 | 21 | — |
| 36 h | 1 | 1 | repetido | 0,0 / 0,0 | 0,0 / 0,0 | 0 | 0 | 0 | 1 / 0 | 0 | — | — |
| 36 h | 4 | 1 | nada preparado | 10,9 / 11,0 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 3 | 0 | 26 | — |
| 36 h | 4 | 1 | repetido | 0,1 / 0,1 | 0,0 / 0,0 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 36 h | 4 | 4 | nada preparado | 17,3 / 21,6 | 0,0 / 0,6 | 4 | 1 | 3 | 2 / 2 | 0 | 48 | — |
| 36 h | 4 | 4 | repetido | 0,1 / 6,9 | 0,0 / 0,0 | 0 | 0 | 1 | 3 / 1 | 0 | 1 | — |
| 36 h | 8 | 1 | nada preparado | 10,1 / 10,1 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 7 | 0 | 21 | — |
| 36 h | 8 | 1 | repetido | 0,2 / 0,2 | 0,1 / 0,1 | 0 | 0 | 0 | 8 / 0 | 0 | — | — |
| 36 h | 8 | 8 | nada preparado | 26,9 / 35,6 | 0,0 / 0,6 | 8 | 2 | 6 | 1 / 7 | 0 | 56 | — |
| 36 h | 8 | 8 | repetido | 0,2 / 7,0 | 0,0 / 0,1 | 0 | 0 | 1 | 6 / 2 | 0 | 2 | — |
| 36 h | 16 | 1 | nada preparado | 10,9 / 12,4 | 0,0 / 0,0 | 1 | 0 | 2 | 8 / 8 | 13 | 22 | — |
| 36 h | 16 | 1 | repetido | 0,2 / 5,8 | 0,1 / 0,1 | 0 | 0 | 0 | 16 / 0 | 5 · falhas: {'miniaturas HTTP 503': 1} | 3 | — |
| 36 h | 16 | 16 | nada preparado | 37,1 / 57,7 | 0,0 / 0,6 | 14 | 4 | 11 | 5 / 9 | 20 · falhas: {'bloco HTTP 503': 2} | 64 | 11,1 |
| 36 h | 16 | 16 | repetido | 0,3 / 19,3 | 0,1 / 0,1 | 2 | 0 | 3 | 11 / 5 | 6 | 26 | — |
| 47 h | 1 | 1 | nada preparado | 10,3 / 10,3 | 0,5 / 0,5 | 1 | 1 | 3 | 0 / 1 | 0 | 23 | — |
| 47 h | 1 | 1 | repetido | 6,8 / 6,8 | 0,0 / 0,0 | 0 | 0 | 1 | 0 / 1 | 0 | 1 | — |
| 47 h | 4 | 1 | nada preparado | 10,6 / 10,6 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 3 | 0 | 26 | — |
| 47 h | 4 | 1 | repetido | 0,1 / 0,1 | 0,0 / 0,0 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 47 h | 4 | 4 | nada preparado | 17,7 / 19,2 | 0,0 / 0,5 | 4 | 1 | 3 | 2 / 2 | 0 | 50 | — |
| 47 h | 4 | 4 | repetido | 0,1 / 6,9 | 0,0 / 0,0 | 0 | 0 | 1 | 3 / 1 | 0 | 1 | — |
| 47 h | 8 | 1 | nada preparado | 10,4 / 10,5 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 7 | 0 | 24 | — |
| 47 h | 8 | 1 | repetido | 0,2 / 0,2 | 0,1 / 0,1 | 0 | 0 | 0 | 8 / 0 | 0 | — | — |
| 47 h | 8 | 8 | nada preparado | 25,7 / 35,8 | 0,0 / 0,6 | 8 | 2 | 6 | 2 / 6 | 0 | 57 | — |
| 47 h | 8 | 8 | repetido | 0,2 / 7,0 | 0,1 / 0,1 | 0 | 0 | 1 | 6 / 2 | 0 | 2 | — |
| 47 h | 16 | 1 | nada preparado | 11,7 / 12,4 | 0,0 / 0,0 | 1 | 0 | 2 | 8 / 8 | 13 | 29 | — |
| 47 h | 16 | 1 | repetido | 0,3 / 6,0 | 0,1 / 0,1 | 0 | 0 | 0 | 16 / 0 | 5 · falhas: {'miniaturas HTTP 503': 1} | 3 | — |
| 47 h | 16 | 16 | nada preparado | 42,1 / 66,4 | 0,0 / 1,8 | 13 | 4 | 12 | 3 / 10 | 23 · falhas: {'bloco HTTP 503': 3} | 68 | 15,4 |
| 47 h | 16 | 16 | repetido | 0,3 / 25,6 | 0,1 / 0,1 | 3 | 0 | 5 | 14 / 2 | 6 · falhas: {'miniaturas HTTP 503': 1} | 38 | — |

Exportação sem ninguém assistindo: 9,7 s.

R2 no teste inteiro: 168 envios, 343 leituras, 4 listagens; pico de 507,7 MB em objetos; o mesmo objeto foi enviado no máximo 1 vez(es).

## Gravação que completa 48 horas durante a sessão

| Verificação | Resultado |
|---|---|
| antes: bloco entregue | OK |
| antes: pedido criado sem pagar | OK |
| depois: novo bloco recusado | OK |
| depois: preço recusado | OK |
| depois: pedido novo recusado | OK |
| depois: link antigo recusado | OK |
| depois: pedido anterior pago e exportado | OK |
| depois: vídeo comprado baixado | OK |
