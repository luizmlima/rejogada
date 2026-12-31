# Gravações por idade

Executado em 2026-12-31T04:17:27+00:00 · 8 núcleos, encoder vaapi · R2 simulado na própria máquina.

> Vídeo e pagamentos sintéticos, clientes HTTP. Medido no servidor físico, com câmeras, vídeo e pagamentos sintéticos.

Tempos em segundos, p50 / p95, do pedido até o primeiro bloco inteiro (quando o player mostra a imagem). “Nada preparado”: ninguém pediu o trecho antes. “Repetido”: mesmo pedido logo depois. Entre 6 e 23 horas, a produção costuma estar no segundo caso, porque o servidor prepara os blocos ao gravar.

| Idade | Pessoas | Trechos | Estado | Primeiro bloco | Miniaturas | Blocos gerados | Tiras geradas | Envios ao R2 | Lidos do R2 / do servidor | Esperas pedidas | CPU (%) | Exportação ao mesmo tempo (s) |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 23 h | 1 | 1 | nada preparado | 8,6 / 8,6 | 0,6 / 0,6 | 1 | 1 | 1 | 1 / 0 | 0 | 22 | — |
| 23 h | 1 | 1 | repetido | 0,0 / 0,0 | 0,0 / 0,0 | 0 | 0 | 0 | 1 / 0 | 0 | — | — |
| 23 h | 4 | 1 | nada preparado | 11,3 / 11,3 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 3 | 0 | 25 | — |
| 23 h | 4 | 1 | repetido | 0,0 / 0,0 | 0,0 / 0,0 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 23 h | 4 | 4 | nada preparado | 20,9 / 25,6 | 0,0 / 1,1 | 4 | 1 | 4 | 2 / 2 | 0 | 47 | 8,0 |
| 23 h | 4 | 4 | repetido | 0,0 / 0,6 | 0,0 / 0,0 | 0 | 0 | 1 | 4 / 0 | 0 | — | — |
| 36 h | 1 | 1 | nada preparado | 8,6 / 8,6 | 0,6 / 0,6 | 1 | 1 | 1 | 1 / 0 | 0 | 22 | — |
| 36 h | 1 | 1 | repetido | 0,0 / 0,0 | 0,0 / 0,0 | 0 | 0 | 0 | 1 / 0 | 0 | — | — |
| 36 h | 4 | 1 | nada preparado | 11,3 / 11,3 | 0,0 / 0,0 | 1 | 0 | 1 | 1 / 3 | 0 | 24 | — |
| 36 h | 4 | 1 | repetido | 0,0 / 0,0 | 0,0 / 0,0 | 0 | 0 | 0 | 4 / 0 | 0 | — | — |
| 36 h | 4 | 4 | nada preparado | 21,9 / 25,6 | 0,0 / 1,1 | 4 | 1 | 4 | 2 / 2 | 0 | 47 | 8,0 |
| 36 h | 4 | 4 | repetido | 0,0 / 0,5 | 0,0 / 0,0 | 0 | 0 | 1 | 4 / 0 | 0 | — | — |

Exportação sem ninguém assistindo: 4,9 s.

R2 no teste inteiro: 16 envios, 27 leituras, 1 listagens; pico de 99,1 MB em objetos; o mesmo objeto foi enviado no máximo 1 vez(es).

## Gravação que completa 48 horas durante a sessão

| Verificação | Resultado |
|---|---|
| antes: bloco entregue | OK |
| antes: pedido criado sem pagar | OK |
| depois: novo bloco recusado | OK |
| depois: preço recusado | OK |
| depois: pedido novo recusado | OK |
| depois: link antigo recusado | OK |
| tempo extra: quem editava ainda vê o trecho | OK |
| tempo extra: quem editava ainda cria o pedido | OK |
| tempo extra: não vale para outro trecho já vencido | OK |
| depois: pedido anterior pago e exportado | OK |
| depois: vídeo comprado baixado | OK |
