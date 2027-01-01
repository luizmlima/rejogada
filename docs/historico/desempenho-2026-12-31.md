# Desempenho: diagnóstico, correções e próximos passos (31/12/2026)

Base: [bateria condensada no servidor físico](../benchmarks/fisico-condensado-2026-12-31/README.md). **Medido** = servidor da arena, salvo indicação. **Estimado** = cálculo. As correções abaixo ainda não foram medidas no servidor.

## Gargalo

Com 16 pessoas, a fila das 2 vagas de vídeo. As exportações do teste ocuparam 73% a 78% delas; as prévias, 26% a 29%. Uma prévia codifica em cerca de 7 s, mas saía uma a cada 12 a 14 s. O motor de vídeo da GPU ficou em cerca de 50% e a CPU em 80% a 84%: o que falta é CPU para decodificar e filtrar, não GPU.

## Correções implementadas

Cada linha é um commit que pode ser desfeito sozinho com `git revert`.

| Commit | O que muda | Evidência | Ganho |
|---|---|---|---|
| `52d191a` | Bloco pronto atende na hora todos os que esperam por ele. Quem é recusado não perde o lugar por 30 s. Fila cheia ainda entrega bloco pronto | 86 recusas de blocos prontos no cache quente; 3 a 16 pedidos por rodada esperaram em média 20 a 28 s por algo já pronto | Estimado: elimina a maior parte dessas recusas e esperas |
| `f449409` | Transferência espera até 4 s por vaga antes do 503. Teto total de banda opcional | cerca de 20 downloads recusados por rodada quente, cada um custando 5 s ou mais | Estimado |
| `eefafa1` | Preparo dos trechos antigos em ociosidade | [preparo-antecipado.md](../preparo-antecipado.md) | Depende do teste físico |
| `e6ea42f` | Salto com recorte aberto pede o bloco comum, não um cortado. O terceiro bloco à frente espera quando a fila passa de 15 s | 4 a 10 blocos por rodada só serviam a uma pessoa | Estimado: menos codificações inúteis |
| `79496d2` | O teste distingue recusa, fila e cancelamento, identifica cada erro de alça e mede trabalho por minuto | defeito reproduzido em 10 de 10 | — |

Não mudaram: vagas de vídeo, tempos de espera, limites por endereço, qualidade, preços, retenção, R2, pagamentos, painel, visual, miniaturas e alças.

**Aprovadas depois** e feitas por opção: par de blocos, prioridade, segunda prévia, preparo das 48 h e banda ociosa. Ver [otimizacoes-experimentais.md](otimizacoes-experimentais.md). Não aprovada: reserva permanente de vaga para prévias.

## Energia

- **Medido:** CPU em média de 2,45 a 2,5 GHz com 75% a 84% de uso; picos de 3,1 a 3,8 GHz; 64 a 70 °C; praticamente nenhuma redução por calor.
- `powersave` neste processador não fixa a frequência mínima; com `intel_pstate` ativo, ele sobe conforme a carga.
- **Hipótese:** o limite de potência do aparelho segura a frequência. A temperatura não é o limite. Faltam as leituras de potência e EPP.
- **Ganho provável:** pequeno se o limite for de potência. Não vale comprar nada nem mudar nada antes de medir.

O roteiro, reversível, está em [homologacao-fisica.md](homologacao-fisica.md#32-testes-curtos-por-grupo-de-otimização).

## Substream das câmeras

Continua desligado. Hoje cada prévia decodifica 1080p para gerar 480p. Com o substream, a decodificação ficaria bem mais barata (estimativa; depende da câmera). A compra sempre usaria o principal. O risco é **vender um instante diferente do mostrado**, se os relógios dos dois fluxos não coincidirem.

Homologação, uma quadra de cada vez, sem ligar para o público:

1. Conferir na câmera codec, resolução, quadros por segundo e intervalo de quadros-chave do substream.
2. Gravar os dois fluxos por uma sessão. Medir o disco extra (a 512 kbps, cerca de 0,23 GB por hora e quadra) e se a gravação principal perdeu algo.
3. Filmar um cronômetro com milissegundos no início, no meio e no fim. Medir a diferença entre os fluxos.
4. Repetir após desligar e religar a câmera e após queda de rede.
5. Aceitar somente se a diferença ficar dentro de um quadro (33 ms) em todas as medições. Uma diferença que varia reprova: o ajuste atual é fixo por quadra.
6. Só então medir a economia com `--etapa capacidade` adaptada e pedir a aprovação.

## Oportunidades

| Oportunidade | Ganho | Evidência | Risco | Complexidade | Cliente percebe | Custo | Teste físico | Situação |
|---|---|---|---|---|---|---|---|---|
| Fila por bloco | alto com 16 | medida | baixo | média | menos espera | nenhum | sim | feito |
| Espera por vaga de transferência | médio | medida | baixo | baixa | menos travadas | nenhum | sim | feito |
| Preparo dos antigos | alto fora do pico | estimada | baixo, opcional | média | abertura imediata | mais energia em ociosidade | sim | aprovado, feito |
| Teto único de banda | protege Pix e página | cálculo | baixo | baixa | estabilidade | nenhum | medir o link | feito, em homologação |
| Duas metades em uma leitura | 15 a 21% da CPU do preparo | nuvem, sintético | médio | média | indireto | nenhum | sim | feito, por opção |
| Segunda prévia simultânea sem exportação | até 2 vezes mais prévias | a medir | médio: calor e gravação | baixa | menos espera | nenhum | sim | feito, por opção |
| Pedido direto passa à frente do antecipado | médio | medida parcial | médio: muda a API | média | menos espera na alça | nenhum | sim | feito, por opção |
| Reserva de uma vaga para prévia sob carga | alto com muitas compras | medida | **atrasa compras** | baixa | troca de prioridade | nenhum | sim | não aprovada |
| Busca direta à segunda metade | 25% da CPU | nuvem | **alto: quadros errados com quadros B** | baixa | — | nenhum | câmeras reais | não fazer agora |
| Substream | alto, incerto | nenhuma | alto: sincronia | alta | indireto | disco | câmeras reais | propor |
| Miniaturas junto com a prévia | baixo | nenhuma | baixo | média | pouco | nenhum | sim | adiar |
| Decodificar na GPU | negativo nos testes anteriores | medida | — | — | — | — | não | descartado |
| Mais vagas de vídeo | nenhum: CPU já em 80% | medida | alto | baixa | pior | nenhum | — | descartado |

## Meta por carga

| Carga | Medido em `1abb05f` | O que falta |
|---|---|---|
| 4 pessoas | todas terminaram, sem erros | manter |
| 8 pessoas | todas terminaram, sem erros | uma rodada só; confirmar |
| 16, cache quente | 31 de 32 terminaram, 19 alças demoraram mais de 60 s | `--etapa pronto` |
| 16, cache frio | 19 de 32 terminaram | `--etapa comercial` e `--etapa extremo` |

## Depende de câmeras e aparelhos reais

Codec, quadros B e intervalo de quadros-chave; custo de decodificar o vídeo real; substream; perda de rede; upload e túnel; Safari em iPhone físico; R2 real; e o ritmo real de compras.
