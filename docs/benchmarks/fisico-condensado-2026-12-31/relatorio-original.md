# Homologação condensada

> Servidor físico, com câmeras, vídeo e pagamentos sintéticos. Não substitui a validação com câmeras, R2, pagamento e iPhone reais.

**5 meta(s) fora, 3 inconclusiva(s), 0 sem dados.**

No cenário original, o tráfego a mais vem do bloco que a alça carrega (coluna "pela alça"); a comparação de mesmo trabalho é a do cenário equivalente. As metas não mudam por isso.

- 8 e 16 pessoas, segunda rodada: repetido. 16 pessoas, cache frio: Blocos repetidos além da referência, Erros funcionais; 16 pessoas, cache quente: Abertura do player (p50), Erros funcionais.

## Metas da versão atual em relação à referência

| Medição | Meta | Limite | Pior resultado | Situação |
|---|---|---|---|---|
| 4 pessoas, cenário original | Tráfego do fluxo homologado, sem miniaturas | 2 | +12.6% (4 usuário(s), cache frio) | INCONCLUSIVO |
| 4 pessoas, cenário original | Tráfego do fluxo homologado, com miniaturas | 2 | +12.9% (4 usuário(s), cache frio) | INCONCLUSIVO |
| 4 pessoas, cenário original | Abertura do player (p50) | 5 | +1.6% (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário original | Exportação (p95) | 5 | -7.9% (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário original | CPU média do servidor | 5 | -0.5 p.p. (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário original | Miniaturas pedidas em duplicidade | 0 | +0 | OK |
| 4 pessoas, cenário original | Blocos repetidos além da referência | 0 | +0 | OK |
| 4 pessoas, cenário original | Câmeras gravando durante o teste | 4 | 4 | OK |
| 4 pessoas, cenário original | Erros funcionais | 0 | 0 (referência: 0) | OK |
| 4 pessoas, cenário equivalente | Tráfego do fluxo homologado, sem miniaturas | 2 | -2.1% (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário equivalente | Tráfego do fluxo homologado, com miniaturas | 2 | -1.7% (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário equivalente | Abertura do player (p50) | 5 | +0.7% (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário equivalente | Exportação (p95) | 5 | -2.3% (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário equivalente | CPU média do servidor | 5 | -0.0 p.p. (4 usuário(s), cache frio) | OK |
| 4 pessoas, cenário equivalente | Miniaturas pedidas em duplicidade | 0 | +0 | OK |
| 4 pessoas, cenário equivalente | Blocos repetidos além da referência | 0 | +0 | OK |
| 4 pessoas, cenário equivalente | Câmeras gravando durante o teste | 4 | 4 | OK |
| 4 pessoas, cenário equivalente | Erros funcionais | 0 | 0 (referência: 0) | OK |
| 8 e 16 pessoas | Tráfego do fluxo homologado, sem miniaturas | 2 | +58.2% (16 usuário(s), cache quente) | FORA |
| 8 e 16 pessoas | Tráfego do fluxo homologado, com miniaturas | 2 | +59.0% (16 usuário(s), cache quente) | FORA |
| 8 e 16 pessoas | Abertura do player (p50) | 5 | +8.9% (16 usuário(s), cache frio) | INCONCLUSIVO |
| 8 e 16 pessoas | Exportação (p95) | 5 | +6.5% (16 usuário(s), cache frio) | FORA |
| 8 e 16 pessoas | CPU média do servidor | 5 | +4.0 p.p. (16 usuário(s), cache quente) | OK |
| 8 e 16 pessoas | Miniaturas pedidas em duplicidade | 0 | +0 | OK |
| 8 e 16 pessoas | Blocos repetidos além da referência | 0 | +4 | FORA |
| 8 e 16 pessoas | Câmeras gravando durante o teste | 4 | 4 | OK |
| 8 e 16 pessoas | Erros funcionais | 0 | 61 (referência: 39) | FORA |

## Requisições repetidas e canceladas

Por rodada, somando todas as pessoas.

| Carga | Versão | Pedidos | Cancelados: na fila / já baixando | Repetidos após cancelar | Repetidos após receber | Baixado de novo (MB) | Perdido em cancelamento (MB) | Vídeo pela alça (MB) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| cenário original · 4 frio | referencia | 40,0 | 4,0 / 0,0 | 0,0 | 0,0 | 0,00 | 0,00 | 0,00 |
| cenário original · 4 frio | anterior | 44,0 | 4,0 / 0,0 | 4,0 | 0,0 | 0,00 | 0,00 | 22,17 |
| cenário original · 4 frio | atual | 44,0 | 4,0 / 0,0 | 4,0 | 0,0 | 0,00 | 0,00 | 22,17 |
| cenário equivalente · 4 frio | referencia | 16,0 | 0,0 / 0,0 | 0,0 | 0,0 | 3,74 | 0,00 | 4,20 |
| cenário equivalente · 4 frio | atual | 12,0 | 0,0 / 0,0 | 0,0 | 0,0 | 0,00 | 0,00 | 7,40 |
| carga · 8 frio | referencia | 80,0 | 6,0 / 2,0 | 6,0 | 0,0 | 0,00 | 0,33 | 0,00 |
| carga · 8 frio | atual | 88,0 | 7,0 / 1,0 | 8,0 | 0,0 | 0,00 | 0,59 | 49,92 |
| carga · 16 frio | referencia | 110,0 | 60,5 / 6,5 | 39,5 | 0,0 | 0,00 | 0,98 | 0,00 |
| carga · 16 frio | atual | 169,5 | 91,5 / 8,5 | 82,5 | 0,0 | 0,00 | 2,69 | 40,72 |
| carga · 16 quente | referencia | 119,5 | 51,5 / 21,0 | 31,0 | 0,0 | 0,00 | 2,13 | 0,00 |
| carga · 16 quente | atual | 199,5 | 76,0 / 21,5 | 64,0 | 0,0 | 0,00 | 0,43 | 76,79 |

## Desempenho e máquina

Tempos em segundos, p50 / p95. CPU, motor de vídeo e temperatura: média / máximo.

| Carga | Versão | Rodadas | Abertura | Bloco pronto | Exportação | Fila da exportação p95 | Falhas HTTP | Timeouts / erros | CPU % | Motor de vídeo % | GPU fora do repouso % | RAM MiB | °C | CPU reduzida por calor (ms) | GPU → CPU | Câmeras, mínimo |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| cenário original · 4 frio | referencia | 1 | 19,6 / 24,7 | 13,2 / 22,7 | 8,5 / 10,1 | 0,3 | 0 | 0 / 0 | 74 / 97 | 29 / 47 | 76 | 2 266 | 70 / 80 | 0 | 0 | 4 |
| cenário original · 4 frio | anterior | 1 | 20,0 / 25,3 | 14,9 / 20,4 | 8,5 / 9,0 | 8,5 | 0 | 0 / 0 | 74 / 96 | 29 / 48 | 77 | 2 313 | 72 / 79 | 10 | 0 | 4 |
| cenário original · 4 frio | atual | 1 | 19,9 / 25,1 | 14,8 / 20,7 | 8,5 / 9,3 | 8,0 | 0 | 0 / 0 | 74 / 95 | 29 / 46 | 77 | 2 317 | 69 / 87 | 1 | 0 | 4 |
| cenário equivalente · 4 frio | referencia | 1 | 19,7 / 24,7 | 10,8 / 18,7 | 8,2 / 8,7 | 8,6 | 0 | 0 / 0 | 70 / 91 | 31 / 48 | 80 | 2 194 | 68 / 74 | 0 | 0 | 4 |
| cenário equivalente · 4 frio | atual | 1 | 19,8 / 25,2 | 13,8 / 19,2 | 8,2 / 8,5 | 8,2 | 0 | 0 / 0 | 70 / 93 | 29 / 49 | 79 | 2 198 | 69 / 79 | 0 | 0 | 4 |
| carga · 8 frio | referencia | 1 | 31,7 / 32,7 | 23,1 / 30,6 | 12,0 / 15,6 | 0,4 | 0 | 0 / 0 | 83 / 99 | 41 / 78 | 82 | 2 547 | 69 / 73 | 0 | 0 | 4 |
| carga · 8 frio | atual | 1 | 32,9 / 34,0 | 23,7 / 31,6 | 11,9 / 14,0 | 0,3 | 0 | 0 / 0 | 82 / 97 | 40 / 80 | 82 | 2 638 | 67 / 72 | 0 | 0 | 4 |
| carga · 16 frio | referencia | 2 | 12,5 / 57,1 | 47,0 / 68,5 | 21,6 / 26,3 | 15,7 | bloco_pedido HTTP 429: 1, bloco_pedido HTTP 503: 9 | 16 / 23 | 77 / 96 | 52 / 86 | 86 | 2 554 | 65 / 77 | 0 | 0 | 4 |
| carga · 16 frio | atual | 2 | 13,6 / 63,5 | 44,4 / 65,6 | 23,0 / 28,0 | 16,0 | 0 | 13 / 41 | 80 / 96 | 49 / 84 | 85 | 2 704 | 65 / 72 | 0 | 0 | 4 |
| carga · 16 quente | referencia | 2 | 11,6 / 23,5 | 0,0 / 59,2 | 22,4 / 32,2 | 16,6 | bloco_pedido HTTP 503: 5 | 6 / 16 | 80 / 99 | 50 / 86 | 85 | 2 661 | 64 / 69 | 0 | 0 | 4 |
| carga · 16 quente | atual | 2 | 12,1 / 31,3 | 0,0 / 53,7 | 24,8 / 32,1 | 16,9 | 0 | 0 / 20 | 84 / 98 | 48 / 86 | 84 | 2 847 | 64 / 69 | 0 | 0 | 4 |

## Serviços da arena

| serviço | antes | depois |
|---|---|---|
| arena-api | ativo | ativo |
| arena-admin | ativo | ativo |
| arena-recorder | inativo | inativo |
| arena-maintenance | ativo | ativo |

## Etapas

| etapa | resultado | segundos |
|---|---|---|
| 1-quatro-original | OK | 958 |
| 2-quatro-equivalente | OK | 335 |
| 3-carga | REVISAR (1) | 2179 |
| 2-quatro-equivalente-repeticao | OK | 0 |
| 1-quatro-original-repeticao | OK | 0 |
| 3-carga-repeticao | REVISAR (1) | 1710 |

## O que continua pendente

- Repetibilidade: uma meta aprovada com uma só rodada não mostra a variação entre rodadas.
- Cenário equivalente com 8 e 16 pessoas: aqui ele só foi medido com 4.
- Estabilidade prolongada: sessão longa, memória ao longo de horas e aquecimento contínuo.
- 8 pessoas com cache quente, celular lento em 4G e 16 pessoas no mesmo Wi-Fi.
- Gravações de 23 e 36 horas com 16 pessoas (aprovadas antes com até 4).
- R2 real, câmeras reais, pagamento real e Safari em iPhone físico.
