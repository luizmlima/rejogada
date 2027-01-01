# Bateria dirigida no servidor físico (31/12/2026)

`97d7723` ("anterior") contra `0296e77` com todas as opções ("final"), executada pela `326fb91`. Servidor da arena (i5-1145G7, VAAPI), navegadores em outro computador, arena fechada. Câmeras, vídeo, compras e R2 sintéticos.

- **Conclusões, causas e decisões:** [docs/desempenho.md](../../desempenho.md).
- [relatorio-original.md](relatorio-original.md): como saiu do servidor. Dois trechos dele não valem: "0 blocos nos 120 s seguintes", na recuperação, olhava só o contador dos antigos (os recentes foram de 5 para 25); e as rodadas "anterior" de "tudo preparado" geraram 8 blocos cada.
- Os JSON são os resultados por cenário e rodada, com tempos individuais, erros e uma amostra da máquina a cada 5 s. Foi retirado só o campo `rastro`, com cada evento de cada navegador.
- `16-frio-r3-parcial` e `16-parcial-r1-parcial` ficaram incompletos porque o notebook congelou.
- `etapas.tsv` traz o resultado de cada etapa; `servicos.tsv`, os serviços antes e depois.
