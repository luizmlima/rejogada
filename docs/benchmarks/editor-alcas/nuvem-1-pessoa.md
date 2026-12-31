# Comparativo do editor

Executado em 2026-12-31T02:37:01+00:00 · 4 núcleos, encoder cpu, rede livre, CPU do celular ÷1

> Vídeo, câmeras e pagamentos sintéticos. Medido em nuvem com 4 núcleos, sem GPU, dividindo a máquina com os navegadores: validação preliminar de software.

| Versão | Commit | Ajustes |
|---|---|---|
| referencia | `12f6a5e871f7` | — |
| atual | `73a55d9b8280` | — |

## Metas: atual em relação a referencia

| Meta | Limite | Pior resultado | Situação |
|---|---|---|---|
| Tráfego do fluxo homologado, sem miniaturas | 2 | +0.1% (1 usuário(s), cache quente) | OK |
| Tráfego do fluxo homologado, com miniaturas | 2 | +0.4% (1 usuário(s), cache quente) | OK |
| Abertura do player (p50) | 5 | +3.3% (1 usuário(s), cache quente) | OK |
| Exportação (p95) | 5 | +7.5% (1 usuário(s), cache frio) | FORA |
| CPU média do servidor | 5 | +8.1 p.p. (1 usuário(s), cache quente) | FORA |
| Miniaturas pedidas em duplicidade | 0 | +0 | OK |
| Blocos repetidos além da referência | 0 | +0 | OK |
| Câmeras gravando durante o teste | 4 | 0 | FORA |
| Erros funcionais | 0 | 0 (referência: 0) | OK |

## Variação entre rodadas da mesma versão

| Carga | Versão | Tráfego (MB) | Abertura p50 (ms) | Exportação p95 (s) | CPU (%) |
|---|---|---|---|---|---|
| 1 usuário(s), frio | referencia | 9,98 a 9,98 | 10 301 a 11 173 | 10,2 a 10,7 | 62,2 a 63,3 |
| 1 usuário(s), frio | atual | 9,99 a 9,99 | 10 575 a 11 070 | 11,0 a 11,5 | 68,3 a 69,0 |
| 1 usuário(s), quente | referencia | 8,06 a 8,06 | 5 988 a 5 994 | 9,1 a 9,9 | 71,3 a 75,8 |
| 1 usuário(s), quente | atual | 8,07 a 8,07 | 6 176 a 6 190 | 10,4 a 10,7 | 81,4 a 81,9 |

## 1 usuário(s), cache frio

| Medida | referencia | atual |
|---|---:|---:|
| Tráfego, fluxo homologado sem miniaturas (MB) | 9,98 | 9,99 |
| Tráfego, fluxo homologado com miniaturas (MB) | 9,98 | 10,01 |
| Tráfego, arrastes intensos (MB) | 4,89 | 8,33 |
| Requisições HTTP | 26 | 34 |
| Entrega média (Mbps) | 1,1 | 1,2 |
| Blocos de vídeo pedidos | 9 | 10 |
| Duplicadas: blocos / miniaturas | 0 / 0 | 0 / 0 |
| Canceladas | 0 | 1 |
| Falhas HTTP | 0 | 0 |
| Abertura até o primeiro quadro, ms | 11 173 / 11 173 / 11 173 | 11 070 / 11 070 / 11 070 |
| Salto até o quadro, ms | 9 190 / 10 686 / 10 686 | 9 815 / 10 921 / 10 921 |
| Alça solta → momento no player, ms | — / — / — | 33 / 40 / 40 |
| No limite do bloco → momento no player, ms | — / — / — | 38 / 38 / 38 |
| Arraste rápido → momento no player, ms | — / — / — | 9 674 / 12 035 / 12 035 |
| Play do recorte → vídeo, ms | 57 / 69 / 69 | 62 / 65 / 65 |
| Quadros de vídeo mostrados nos arrastes | 154 | 24 |
| Miniaturas pedidas | 0,0 | 6,0 |
| Tráfego das miniaturas (kB) | 0 | 78 |
| Tarefas longas nos arrastes | 0 | 0 |
| Interface no arraste, intervalo p95 (ms) | 16,8 | 16,8 |
| Exportação paga → pronta, s | 8,9 / 10,7 / 10,7 | 9,7 / 11,5 / 11,5 |
| CPU da máquina, média (%) | 62,8 | 68,7 |
| CPU da API e FFmpeg (s) | 248,4 | 339,1 |
| Blocos / imagens gerados | 9,0 / 0,0 | 13,0 / 6,0 |
| RAM em uso, média (MiB) | 1 139 | 1 186 |
| GPU ocupada, média (%) | — | — |
| GPU vídeo, média (%) | — | — |
| Temperatura máxima (°C) | — | — |
| Reduções de velocidade por calor | — | — |
| Disco lido (MiB/s) | 0,00 | 0,00 |
| Disco escrito (MiB/s) | 3,37 | 3,40 |
| Envios ao R2 | 0 | 0 |
| Mínimo de câmeras gravando | 0 | 0 |
| Erros funcionais | 0 | 0 |

## 1 usuário(s), cache quente

| Medida | referencia | atual |
|---|---:|---:|
| Tráfego, fluxo homologado sem miniaturas (MB) | 8,06 | 8,07 |
| Tráfego, fluxo homologado com miniaturas (MB) | 8,06 | 8,09 |
| Tráfego, arrastes intensos (MB) | 4,89 | 8,33 |
| Requisições HTTP | 24 | 33 |
| Entrega média (Mbps) | 1,7 | 1,9 |
| Blocos de vídeo pedidos | 8 | 10 |
| Duplicadas: blocos / miniaturas | 0 / 0 | 0 / 0 |
| Canceladas | 0 | 1 |
| Falhas HTTP | 0 | 0 |
| Abertura até o primeiro quadro, ms | 5 994 / 5 994 / 5 994 | 6 190 / 6 190 / 6 190 |
| Salto até o quadro, ms | 5 901 / 5 959 / 5 959 | 5 926 / 5 942 / 5 942 |
| Alça solta → momento no player, ms | — / — / — | 38 / 45 / 45 |
| No limite do bloco → momento no player, ms | — / — / — | 27 / 27 / 27 |
| Arraste rápido → momento no player, ms | — / — / — | 5 874 / 5 959 / 5 959 |
| Play do recorte → vídeo, ms | 83 / 90 / 90 | 78 / 79 / 79 |
| Quadros de vídeo mostrados nos arrastes | 149 | 24 |
| Miniaturas pedidas | 0,0 | 6,0 |
| Tráfego das miniaturas (kB) | 0 | 78 |
| Tarefas longas nos arrastes | 0 | 0 |
| Interface no arraste, intervalo p95 (ms) | 16,7 | 16,8 |
| Exportação paga → pronta, s | 8,4 / 9,9 / 9,9 | 10,2 / 10,7 / 10,7 |
| CPU da máquina, média (%) | 73,5 | 81,7 |
| CPU da API e FFmpeg (s) | 180,2 | 244,1 |
| Blocos / imagens gerados | 8,0 / 0,0 | 9,5 / 0,0 |
| RAM em uso, média (MiB) | 1 180 | 1 214 |
| GPU ocupada, média (%) | — | — |
| GPU vídeo, média (%) | — | — |
| Temperatura máxima (°C) | — | — |
| Reduções de velocidade por calor | — | — |
| Disco lido (MiB/s) | 0,00 | 0,00 |
| Disco escrito (MiB/s) | 4,17 | 4,27 |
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
