# Desempenho: o que foi medido, mantido e descartado

Servidor da arena (Intel i5-1145G7, VAAPI), 31/12/2026, com câmeras, vídeo, compras e R2 **sintéticos** e navegadores em outro computador. Não substitui câmeras, internet, R2, Pix e celulares reais. Dados: [fisico-ampliado-2026-12-31](benchmarks/fisico-ampliado-2026-12-31/README.md). Todas as medições: [benchmarks](benchmarks/README.md).

## Resultado

"Anterior" é a `97d7723`; "final", a `0296e77` com todas as opções. Cada cenário tem de 1 a 3 rodadas: diferenças pequenas não provam nada.

| Cenário | Visitas concluídas, anterior → final | Abertura do vídeo p50 (s) | Paga → pronta p95 (s) |
|---|---|---:|---:|
| 8 pessoas, nada preparado | 8/8 → 8/8 | 21,2 → 15,6 | 8,2 → 8,7 |
| 16 pessoas, nada preparado | 16/16 → 16/16; com falha de alça: 6 → 0 | 21,4 → 13,5 | 8,7 → 13,2 |
| 16 pessoas, metade preparada | 16/16 → 16/16 | 20,4 → 8,0 | 9,2 → 8,7 |
| 16 pessoas, tudo preparado | 16/16 → 16/16 | 12,0 → 7,9 | 7,1 → 7,1 |
| Extremo: 16 pessoas e 8 compras por minuto | 15/16 → 16/16 | 24,3 → 13,5 | 11,2 → 12,7 |

As quatro câmeras gravaram sem parar e nenhuma compra se perdeu em nenhum cenário. No extremo, 7 pessoas de uma das rodadas finais ainda tiveram uma alça que não mostrou o ponto em 60 s: é o limite deste computador, não um defeito.

## Diagnóstico do relatório

| Achado | Causa | Ação |
|---|---|---|
| Compra p95 de 8,7 para 13,2 s | Codificar a compra continuou levando 7,9 s. Duas prévias ocupavam as duas vagas de vídeo, e a compra esperou 4,7 s | A segunda prévia é interrompida quando chega uma compra |
| CPU de 63% para 81% | A mesma quantidade de blocos em 10% menos tempo, e duas codificações juntas dividem os mesmos núcleos: 20% mais CPU por vídeo, 21% mais vídeos por minuto. Não há trabalho repetido | Nenhuma |
| Uma pessoa com 7 fluxos ficou com 17 Mbps e deixou outras sem nada | Os lugares eram por transferência | Lugares por visita, com cookie de sessão; por endereço só na falta dele |
| Compra a 10 Mbps recebia 6 | Dois limites eram esperados um após o outro | Agora são contados ao mesmo tempo. Nenhum teto mudou |
| Preparo "não retomou" em 2 minutos | Erro do relatório, que só olhava o contador dos antigos. Os recentes foram de 5 para 25 | Só o relatório |
| 99 °C | Ocorreu no modo **antigo** de preparo; o atual ficou em 90. Médias de 66 a 74 e, em cada rodada, no máximo 106 ms de redução por calor | Nenhuma; proteções térmicas mantidas |
| "REVISAR" na recuperação | Uma alça esperou mais de 60 s; 16 de 16 visitas e 15 de 15 compras terminaram | Nenhuma |
| Duas rodadas parciais | O notebook congelou. Nenhuma delas muda a conclusão | Não repetir a bateria |

**As três correções foram verificadas só em ambiente de desenvolvimento.** O efeito no servidor depende da [validação curta](implantacao.md#validação-física-curta).

Banda depois da correção, na API real e em ambiente de desenvolvimento: 35,9 Mbps com o R2 parado e 28,0 com ele enviando. Com uma pessoa abrindo 7 ou 12 fluxos, ela recebeu 5,9 e cada uma das outras três 2,9 Mbps, também no mesmo Wi-Fi.

## Mantido

| Otimização | Por quê |
|---|---|
| Codificar na GPU; decodificar e filtrar na CPU | combinação mais rápida medida neste computador |
| Miniaturas estáticas | mostram o ponto enquanto a alça está presa, sem gerar quadros |
| Alças no próprio player; bloco só ao soltar | sem serviço nem FFmpeg por movimento |
| Uma fila por bloco, com reaproveitamento | várias pessoas no mesmo trecho custam uma codificação |
| Busca antecipada que diminui com rede lenta ou servidor cheio | |
| Ordem: gravação, compra, pedido direto, busca antecipada, preparo | |
| Preparo das 48 h quando o servidor está ocioso, só em disco | bloco pronto abre em milissegundos |
| Dois blocos de um mesmo arquivo por vez no preparo | 10 s de CPU por bloco, contra 14 a 20 |
| Segunda prévia simultânea, só sem compra e abaixo de 88 °C | 21% mais vídeos por minuto |
| Teto único de banda e uso da parte ociosa do R2 | |

## Descartado

| Experimento | Motivo |
|---|---|
| Decodificar ou filtrar na GPU | mais lento do que na CPU neste computador |
| Mudar o perfil de energia | sem evidência de ganho que justificasse o calor |
| Quadros individuais por movimento da alça, e modo híbrido | endpoint e processos a mais; o player resolve |
| Reservar uma vaga de vídeo para prévias | atrasaria compras |
| Emprestar banda dos vídeos ao R2 | o R2 já tem mais do que o uso projetado pede |
| Modos antigos de prévia e de exportação, e suas opções | substituídos pelo caminho homologado; removidos |
| Aumentar prazos ou limites para esconder recusas | nunca adotado |

## Limites conhecidos

- Trechos que ninguém preparou, abertos por muita gente ao mesmo tempo, ainda esperam dezenas de segundos.
- Quem falsifica muitos cookies conta como várias pessoas. O teto global continua valendo.
- O link de 50 Mbps é hipótese.
