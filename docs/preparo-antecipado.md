# Preparo antecipado das prévias

Um bloco de 30 s já codificado abre em milissegundos. Um bloco novo custa cerca de 4 a 7 s de codificação e, com 16 pessoas e muitas exportações, espera de mais de um minuto. Preparar antes, quando o servidor está ocioso, é a maior oportunidade de velocidade sem novo equipamento.

## Como funciona

**Aprovado em 31/12/2026.** Ligado no perfil de exemplo; ainda não instalado no servidor.

| | Trechos recentes | Trechos antigos |
|---|---|---|
| Chave | `ARENA_PREVIEW_WARM=1` | também `ARENA_PREVIEW_BACKLOG=1` |
| O que prepara | últimos 10 minutos fechados | o que faltar das 48 h, do mais novo para o mais velho |
| Quando | sem cliente esperando prévia | ninguém pediu prévia nova há 30 s, **nenhuma** exportação ou vaga de vídeo em uso, CPU abaixo de 80 °C e 1 GiB de memória livre |
| Limite | uma codificação por vez, prioridade mínima | o mesmo; volta aos recentes a cada 20 s |
| Destino | disco local e, conforme a regra atual, R2 | **somente disco local** |

Os antigos param quando o cache chega à reserva (18 GiB menos 512 MiB) ou o disco ao limite de segurança. Nada é apagado para abrir espaço, e a última hora da janela não é preparada. Um bloco já pronto nunca é refeito. Após reiniciar, os prontos são reconhecidos no disco sem codificar. Miniaturas continuam sendo geradas por demanda.

Se um cliente ou uma compra chegar, a geração de um trecho antigo é interrompida em até 0,1 s e recomeça depois. Nos trechos recentes, isso depende de `ARENA_PREVIEW_PRIORITY=1`; sem ela, o cliente espera terminar. A gravação é outro processo, com prioridade maior, e o preparo usa a menor.

O preparo dos antigos nunca envia nada ao R2. Um trecho antigo só vai para o R2 quando um cliente o abre, como já acontecia.

## Capacidade (estimativa, a confirmar com `--etapa preparo`)

- Quatro quadras fecham 8 blocos por minuto. A cerca de 3,6 s cada, são 29 s de trabalho por minuto: metade de uma vaga.
- Uma hora das quatro quadras são 480 blocos: cerca de 29 minutos de servidor ocioso.
- Um fim de semana cheio pode chegar a 8.640 blocos em 48 h, cerca de 16 GB. Cabe nos 18 GiB, com pouca folga.

O tempo de 3,6 s é da medição de operações isoladas na etapa A. Com jogos gravando e clientes navegando, será maior.

## Por que não acompanhou no teste

Com 16 pessoas pedindo sem parar, o preparo cede a vaga, de propósito: fez de 0 a 1 bloco por rodada. O ganho precisa vir **antes** do movimento: entre jogos, na madrugada e na manhã. É isso que os trechos antigos preenchem.

## Como acompanhar

`storage/.media-delivery.json`, campo `preparation`: preparados recentes e antigos, quantos faltam e o atraso entre o fim do bloco e a prévia pronta. Ainda não aparece no painel.

## Para ligar

1. Acrescente `ARENA_PREVIEW_BACKLOG=1` ao mesmo arquivo de ambiente que já contém `ARENA_PREVIEW_WARM=1` e `ARENA_PREVIEW_CACHE_MAX_MIB=18432`.
2. Reinicie só a API, fora do horário de jogos e sem pedido em andamento.
3. No dia seguinte, confira `preparation`, espaço em disco e temperatura.

Para desfazer, remova a linha e reinicie a API. Os blocos prontos continuam válidos.

## Duas metades em uma leitura

`ARENA_PREVIEW_PAIR=1`, experimental, reduz a CPU deste preparo. Ver [otimizacoes-experimentais.md](otimizacoes-experimentais.md).
