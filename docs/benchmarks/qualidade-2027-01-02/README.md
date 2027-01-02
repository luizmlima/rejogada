# Compressão do vídeo comprado: QP 24, 26, 28 e 30

## Na GPU do servidor

Medido pelo operador em 02/01/2027, com o mesmo roteiro. Valores informados por ele; os de QP 26 e 30 não foram registrados aqui.

| QP | Dia, 30 s | Noite com ruído, 30 s | Exportação de 12 s |
|---|---:|---:|---:|
| 24 | 9 MB | 25,1 MB | 2,1 s |
| **28** | 3 MB | 15,3 MB | 2,1 s |

O QP 28 ficou com 33% e 61% do tamanho do QP 24, sem mudar o tempo. **Mantido por decisão do responsável.** O vídeo ainda é sintético: falta a quadra real, de dia e à noite.

## Na nuvem

Medido em 02/01/2027, **sem GPU**: preliminar. Serve para comparar níveis entre si, não para prever o tamanho de um jogo real. Vídeo: 12 s sintéticos em 1080p a 30 FPS, com quadra, quatro jogadores, bola rápida e ruído de câmera, gravados a 4 Mbps. O mesmo trecho passa pela exportação real em cada nível. Tamanhos convertidos para 30 s.

"Simulado" é o x264 com QP constante, o modo que a GPU usa. SSIM e PSNR comparam com uma exportação sem perda: quanto maior, mais parecido.

| QP | Dia: 30 s, taxa, SSIM / PSNR | Noite com ruído: 30 s, taxa, SSIM / PSNR | Tamanho contra QP 24 |
|---|---|---|---|
| 24 | 5,7 MB, 1,5 Mbps, 0,942 / 40,9 | 23,5 MB, 6,3 Mbps, 0,976 / 44,6 | — |
| 26 | 3,4 MB, 0,9 Mbps, 0,925 / 39,7 | 18,9 MB, 5,1 Mbps, 0,967 / 43,3 | 60% e 80% |
| **28** | 2,3 MB, 0,6 Mbps, 0,909 / 38,7 | 15,6 MB, 4,2 Mbps, 0,957 / 42,1 | 40% e 66% |
| 30 | 1,5 MB, 0,4 Mbps, 0,893 / 38,0 | 12,5 MB, 3,3 Mbps, 0,947 / 41,1 | 26% e 53% |

**Imagem:** nos quadros parados, jogadores e linhas ficam iguais nos quatro níveis. O que se perde é a textura fina do piso e do ruído, mais visível em 30. Bola, rosto e movimento reais só se avaliam com a câmera.

**Tempo e processamento:** de 4 a 9 s por exportação de 12 s e de 8 a 15 s de CPU, um pouco menos nos níveis maiores. Na GPU o tempo muda menos, porque leitura e filtros continuam na CPU.

## Quando a GPU falha

A CPU refazia com CRF 18, sem relação com o QP. Era o pior caso de tamanho. Agora o CRF acompanha o mesmo ajuste: QP menos 2.

| | Dia | Noite com ruído |
|---|---|---|
| Antes: CRF 18 | 22,9 MB por 30 s | 47,5 MB por 30 s |
| Agora: CRF 26 (QP 28) | 5,1 MB por 30 s | 18,7 MB por 30 s |

CRF 26 fica um pouco maior e mais nítido que o QP 28 simulado, de propósito. O CRF 28 daria 3,1 e 14,8 MB.

## Repetir na GPU do servidor

[`qualidade.py`](../../../infrastructure/benchmarks/qualidade.py) usa pasta temporária: não lê nem grava nada da arena. Execute com a arena fechada.

```bash
cd ~/rejogada-comparativo && .venv/bin/python infrastructure/benchmarks/qualidade.py --encoder vaapi --report /tmp/rejogada-qualidade-gpu
```
