# Comparativo do editor

Executado em 2026-12-31T03:42:25+00:00 · 8 núcleos, encoder vaapi, rede livre, CPU do celular ÷1

> Vídeo, câmeras e pagamentos sintéticos. Medido no servidor físico, com câmeras, vídeo e pagamentos sintéticos.

| Versão | Commit | Ajustes |
|---|---|---|
| referencia | `12f6a5e871f7` | — |
| atual | `cf07a7f50da8` | — |

## Metas: atual em relação a referencia

| Meta | Limite | Pior resultado | Situação |
|---|---|---|---|
| Tráfego do fluxo homologado, sem miniaturas | 2 | +17.4% (4 usuário(s), cache frio) | FORA |
| Tráfego do fluxo homologado, com miniaturas | 2 | +17.9% (4 usuário(s), cache frio) | FORA |
| Abertura do player (p50) | 5 | +4.4% (4 usuário(s), cache frio) | OK |
| Exportação (p95) | 5 | -2.5% (1 usuário(s), cache frio) | OK |
| CPU média do servidor | 5 | +4.1 p.p. (1 usuário(s), cache frio) | OK |
| Miniaturas pedidas em duplicidade | 0 | +0 | OK |
| Blocos repetidos além da referência | 0 | +4 | FORA |
| Câmeras gravando durante o teste | 4 | 0 | FORA |
| Erros funcionais | 0 | 0 (referência: 0) | OK |

## Variação entre rodadas da mesma versão

| Carga | Versão | Tráfego (MB) | Abertura p50 (ms) | Exportação p95 (s) | CPU (%) |
|---|---|---|---|---|---|
| 1 usuário(s), frio | referencia | 9,64 a 9,64 | 11 129 a 11 198 | 7,9 a 7,9 | 44,0 a 45,8 |
| 1 usuário(s), frio | atual | 9,64 a 9,64 | 11 142 a 11 193 | 7,7 a 7,7 | 49,0 a 49,2 |
| 1 usuário(s), quente | referencia | 7,78 a 7,78 | 6 060 a 6 080 | 7,4 a 7,7 | 59,3 a 60,1 |
| 1 usuário(s), quente | atual | 7,79 a 7,79 | 6 059 a 6 085 | 7,2 a 7,4 | 56,0 a 57,4 |
| 4 usuário(s), frio | referencia | 32,86 a 32,86 | 16 047 a 17 880 | 9,3 a 9,6 | 74,2 a 74,4 |
| 4 usuário(s), frio | atual | 38,58 a 38,58 | 16 761 a 18 989 | 9,0 a 9,0 | 74,0 a 74,4 |
| 4 usuário(s), quente | referencia | 31,11 a 31,11 | 6 220 a 6 238 | 9,1 a 9,6 | 68,7 a 69,8 |
| 4 usuário(s), quente | atual | 31,14 a 31,14 | 6 261 a 6 287 | 8,0 a 8,0 | 64,5 a 66,3 |

## 1 usuário(s), cache frio

| Medida | referencia | atual |
|---|---:|---:|
| Tráfego, fluxo homologado sem miniaturas (MB) | 9,64 | 9,64 |
| Tráfego, fluxo homologado com miniaturas (MB) | 9,64 | 9,67 |
| Tráfego, arrastes intensos (MB) | 4,71 | 8,03 |
| Requisições HTTP | 26 | 34 |
| Entrega média (Mbps) | 1,0 | 1,0 |
| Blocos de vídeo pedidos | 9 | 10 |
| Duplicadas: blocos / miniaturas | 0 / 0 | 0 / 0 |
| Canceladas | 0 | 0 |
| Falhas HTTP | 0 | 0 |
| Abertura até o primeiro quadro, ms | 11 198 / 11 198 / 11 198 | 11 193 / 11 193 / 11 193 |
| Salto até o quadro, ms | 10 061 / 11 251 / 11 251 | 9 874 / 11 391 / 11 391 |
| Alça solta → momento no player, ms | — / — / — | 38 / 52 / 52 |
| No limite do bloco → momento no player, ms | — / — / — | 43 / 43 / 43 |
| Arraste rápido → momento no player, ms | — / — / — | 12 493 / 16 774 / 16 774 |
| Play do recorte → vídeo, ms | 84 / 84 / 84 | 77 / 79 / 79 |
| Quadros de vídeo mostrados nos arrastes | 143 | 28 |
| Miniaturas pedidas | 0,0 | 6,0 |
| Tráfego das miniaturas (kB) | 0 | 75 |
| Tarefas longas nos arrastes | 0 | 0 |
| Interface no arraste, intervalo p95 (ms) | 16,7 | 16,8 |
| Exportação paga → pronta, s | 6,9 / 7,9 / 8,0 | 7,2 / 7,7 / 7,7 |
| CPU da máquina, média (%) | 44,9 | 49,1 |
| CPU da API e FFmpeg (s) | 361,1 | 463,9 |
| Blocos / imagens gerados | 11,5 / 0,0 | 14,0 / 6,0 |
| RAM em uso, média (MiB) | 2 023 | 2 064 |
| GPU ocupada, média (%) | 61,5 | 64,1 |
| GPU vídeo, média (%) | 26,4 | 27,2 |
| Temperatura máxima (°C) | 88,0 | 89,0 |
| Reduções de velocidade por calor | 620 | 0 |
| Disco lido (MiB/s) | 0,00 | 0,00 |
| Disco escrito (MiB/s) | 3,89 | 4,06 |
| Envios ao R2 | 0 | 0 |
| Mínimo de câmeras gravando | 0 | 0 |
| Erros funcionais | 0 | 0 |

## 1 usuário(s), cache quente

| Medida | referencia | atual |
|---|---:|---:|
| Tráfego, fluxo homologado sem miniaturas (MB) | 7,78 | 7,79 |
| Tráfego, fluxo homologado com miniaturas (MB) | 7,78 | 7,82 |
| Tráfego, arrastes intensos (MB) | 4,71 | 8,03 |
| Requisições HTTP | 24 | 32 |
| Entrega média (Mbps) | 1,6 | 1,8 |
| Blocos de vídeo pedidos | 8 | 9 |
| Duplicadas: blocos / miniaturas | 0 / 0 | 0 / 0 |
| Canceladas | 0 | 0 |
| Falhas HTTP | 0 | 0 |
| Abertura até o primeiro quadro, ms | 6 080 / 6 080 / 6 080 | 6 085 / 6 085 / 6 085 |
| Salto até o quadro, ms | 5 720 / 5 745 / 5 745 | 5 723 / 5 746 / 5 746 |
| Alça solta → momento no player, ms | — / — / — | 92 / 94 / 94 |
| No limite do bloco → momento no player, ms | — / — / — | 41 / 41 / 41 |
| Arraste rápido → momento no player, ms | — / — / — | 5 676 / 5 690 / 5 690 |
| Play do recorte → vídeo, ms | 70 / 75 / 75 | 74 / 76 / 76 |
| Quadros de vídeo mostrados nos arrastes | 123 | 24 |
| Miniaturas pedidas | 0,0 | 6,0 |
| Tráfego das miniaturas (kB) | 0 | 75 |
| Tarefas longas nos arrastes | 0 | 0 |
| Interface no arraste, intervalo p95 (ms) | 16,8 | 16,8 |
| Exportação paga → pronta, s | 7,4 / 7,7 / 7,7 | 7,2 / 7,4 / 7,4 |
| CPU da máquina, média (%) | 59,7 | 56,7 |
| CPU da API e FFmpeg (s) | 263,4 | 292,3 |
| Blocos / imagens gerados | 9,0 / 0,0 | 10,5 / 0,0 |
| RAM em uso, média (MiB) | 2 082 | 2 111 |
| GPU ocupada, média (%) | 74,9 | 76,5 |
| GPU vídeo, média (%) | 28,6 | 29,1 |
| Temperatura máxima (°C) | 83,0 | 82,0 |
| Reduções de velocidade por calor | 40 | 0 |
| Disco lido (MiB/s) | 0,00 | 0,00 |
| Disco escrito (MiB/s) | 4,57 | 4,27 |
| Envios ao R2 | 0 | 0 |
| Mínimo de câmeras gravando | 4 | 4 |
| Erros funcionais | 0 | 0 |

## 4 usuário(s), cache frio

| Medida | referencia | atual |
|---|---:|---:|
| Tráfego, fluxo homologado sem miniaturas (MB) | 32,86 | 38,58 |
| Tráfego, fluxo homologado com miniaturas (MB) | 32,86 | 38,73 |
| Tráfego, arrastes intensos (MB) | 18,81 | 27,15 |
| Requisições HTTP | 96 | 134 |
| Entrega média (Mbps) | 2,1 | 2,4 |
| Blocos de vídeo pedidos | 32 | 38 |
| Duplicadas: blocos / miniaturas | 0 / 0 | 4 / 0 |
| Canceladas | 4 | 4 |
| Falhas HTTP | 0 | 0 |
| Abertura até o primeiro quadro, ms | 16 047 / 23 589 / 23 589 | 16 761 / 25 011 / 25 011 |
| Salto até o quadro, ms | 20 920 / 25 466 / 25 618 | 19 706 / 25 077 / 25 212 |
| Alça solta → momento no player, ms | — / — / — | 5 745 / 21 922 / 21 922 |
| No limite do bloco → momento no player, ms | — / — / — | 50 / 58 / 58 |
| Arraste rápido → momento no player, ms | — / — / — | 15 220 / 22 989 / 23 445 |
| Play do recorte → vídeo, ms | 91 / 136 / 136 | 92 / 125 / 125 |
| Quadros de vídeo mostrados nos arrastes | 373 | 146 |
| Miniaturas pedidas | 0,0 | 28,0 |
| Tráfego das miniaturas (kB) | 0 | 350 |
| Tarefas longas nos arrastes | 0 | 0 |
| Interface no arraste, intervalo p95 (ms) | 16,8 | 16,7 |
| Exportação paga → pronta, s | 8,5 / 9,6 / 9,6 | 8,5 / 9,0 / 9,0 |
| CPU da máquina, média (%) | 74,3 | 74,2 |
| CPU da API e FFmpeg (s) | 935,1 | 1 076,8 |
| Blocos / imagens gerados | 37,0 / 0,0 | 38,5 / 26,0 |
| RAM em uso, média (MiB) | 2 208 | 2 263 |
| GPU ocupada, média (%) | 76,9 | 77,8 |
| GPU vídeo, média (%) | 28,6 | 29,0 |
| Temperatura máxima (°C) | 76,0 | 76,0 |
| Reduções de velocidade por calor | 0 | 0 |
| Disco lido (MiB/s) | 0,01 | 0,00 |
| Disco escrito (MiB/s) | 4,54 | 4,79 |
| Envios ao R2 | 0 | 0 |
| Mínimo de câmeras gravando | 4 | 4 |
| Erros funcionais | 0 | 0 |

## 4 usuário(s), cache quente

| Medida | referencia | atual |
|---|---:|---:|
| Tráfego, fluxo homologado sem miniaturas (MB) | 31,11 | 31,14 |
| Tráfego, fluxo homologado com miniaturas (MB) | 31,11 | 31,24 |
| Tráfego, arrastes intensos (MB) | 18,81 | 27,15 |
| Requisições HTTP | 88 | 120 |
| Entrega média (Mbps) | 6,0 | 6,5 |
| Blocos de vídeo pedidos | 28 | 32 |
| Duplicadas: blocos / miniaturas | 0 / 0 | 0 / 0 |
| Canceladas | 0 | 0 |
| Falhas HTTP | 0 | 0 |
| Abertura até o primeiro quadro, ms | 6 220 / 6 286 / 6 286 | 6 265 / 6 369 / 6 369 |
| Salto até o quadro, ms | 5 701 / 5 752 / 5 754 | 5 725 / 5 773 / 5 781 |
| Alça solta → momento no player, ms | — / — / — | 90 / 123 / 123 |
| No limite do bloco → momento no player, ms | — / — / — | 38 / 50 / 50 |
| Arraste rápido → momento no player, ms | — / — / — | 5 672 / 5 763 / 5 772 |
| Play do recorte → vídeo, ms | 72 / 83 / 83 | 65 / 98 / 98 |
| Quadros de vídeo mostrados nos arrastes | 416 | 160 |
| Miniaturas pedidas | 0,0 | 24,0 |
| Tráfego das miniaturas (kB) | 0 | 300 |
| Tarefas longas nos arrastes | 0 | 0 |
| Interface no arraste, intervalo p95 (ms) | 16,7 | 16,8 |
| Exportação paga → pronta, s | 7,7 / 9,6 / 9,6 | 7,7 / 8,0 / 8,0 |
| CPU da máquina, média (%) | 69,2 | 65,4 |
| CPU da API e FFmpeg (s) | 262,6 | 299,6 |
| Blocos / imagens gerados | 9,0 / 0,0 | 10,5 / 0,0 |
| RAM em uso, média (MiB) | 2 258 | 2 277 |
| GPU ocupada, média (%) | 72,1 | 74,7 |
| GPU vídeo, média (%) | 28,4 | 29,4 |
| Temperatura máxima (°C) | 86,0 | 79,0 |
| Reduções de velocidade por calor | 0 | 0 |
| Disco lido (MiB/s) | 0,00 | 0,00 |
| Disco escrito (MiB/s) | 4,40 | 4,55 |
| Envios ao R2 | 0 | 0 |
| Mínimo de câmeras gravando | 4 | 4 |
| Erros funcionais | 0 | 0 |

## Gravação durante as rodadas

| Versão | Cobertura mínima entre as quadras |
|---|---:|
| referencia | 100,0 % |
| atual | 100,0 % |

Três valores separados por barra são p50 / p95 / p99. “—”: não existe nesta versão ou não foi possível medir nesta máquina.
Situação INCONCLUSIVO: passou do limite, mas a diferença não supera a variação entre rodadas da mesma versão (ou só houve uma rodada, ou a referência também falhou). Não é aprovação: repita com mais rodadas.
