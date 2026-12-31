# Preparo antecipado das prévias

Um bloco de 30 s já codificado abre em milissegundos. Um bloco novo custa cerca de 4 a 7 s de codificação e, com 16 pessoas e muitas exportações, espera de mais de um minuto. Preparar antes, quando o servidor está ocioso, é a maior oportunidade de velocidade sem novo equipamento.

## Como funciona

| | Trechos recentes | Trechos antigos (novo, desligado por padrão) |
|---|---|---|
| Chave | `ARENA_PREVIEW_WARM=1` | também `ARENA_PREVIEW_BACKLOG=1` |
| O que prepara | últimos 10 minutos fechados | o que faltar das 48 h, do mais novo para o mais velho |
| Quando | sem cliente esperando prévia | ninguém pediu prévia nova há 30 s e **nenhuma** exportação ou vaga de vídeo em uso |
| Limite | uma codificação por vez, prioridade mínima | o mesmo; volta aos recentes a cada 20 s |
| Destino | disco local e, conforme a regra atual, R2 | **somente disco local** |

Os antigos param quando o cache chega à reserva (18 GiB menos 512 MiB) ou o disco ao limite de segurança. Nada é apagado para abrir espaço, e a última hora da janela não é preparada. Um bloco já pronto nunca é refeito. Após reiniciar, os prontos são reconhecidos no disco sem codificar. Miniaturas continuam sendo geradas por demanda.

Se um cliente chegar no meio de uma codificação antecipada, ele espera só ela terminar. Nenhum limite de vagas aumentou.

## Capacidade (estimativa, a confirmar com `--etapa capacidade`)

- Quatro quadras fecham 8 blocos por minuto. A cerca de 3,6 s cada, são 29 s de trabalho por minuto: metade de uma vaga.
- Uma hora das quatro quadras são 480 blocos: cerca de 29 minutos de servidor ocioso.
- Um fim de semana cheio pode chegar a 8.640 blocos em 48 h, cerca de 16 GB. Cabe nos 18 GiB, com pouca folga.

O tempo de 3,6 s é da medição de operações isoladas na etapa A. Com jogos gravando e clientes navegando, será maior.

## Por que não acompanhou no teste

Com 16 pessoas pedindo sem parar, o preparo cede a vaga, de propósito: fez de 0 a 1 bloco por rodada. O ganho precisa vir **antes** do movimento: entre jogos, na madrugada e na manhã. É isso que os trechos antigos preenchem.

## Como acompanhar

`storage/.media-delivery.json`, campo `preparation`: preparados recentes e antigos, quantos faltam e o atraso entre o fim do bloco e a prévia pronta. Ainda não aparece no painel.

## Para ligar, depois do teste físico

1. Acrescente `ARENA_PREVIEW_BACKLOG=1` ao mesmo arquivo de ambiente que já contém `ARENA_PREVIEW_WARM=1` e `ARENA_PREVIEW_CACHE_MAX_MIB=18432`.
2. Reinicie só a API, fora do horário de jogos e sem pedido em andamento.
3. No dia seguinte, confira `preparation`, espaço em disco e temperatura.

Para desfazer, remova a linha e reinicie a API. Os blocos prontos continuam válidos.

## Próximo ganho possível, não implementado

Hoje, para codificar a segunda metade de um arquivo de um minuto, o FFmpeg decodifica também a primeira. Ler o arquivo uma vez e gerar as duas metades gastou 18% menos CPU em teste sintético na nuvem (15,2 contra 18,5 s de CPU). Muda o caminho de geração das prévias, então depende de aprovação e de `--etapa capacidade` no servidor.
