# Gravações entre 24 e 48 horas

Levantamento de 31/12/2026, atualizado com o cache local de 48 h aprovado no mesmo dia.

## Como funciona hoje

| Item | Comportamento | Conferido por |
|---|---|---|
| Vídeo original | Fica no servidor por 7 dias. Entre 24 e 48 h está sempre disponível para gerar prévias e exportar. | `storage_manager.py` |
| Prévia no servidor | Vale 48 h **desde que foi gerada**, não desde a gravação. A prévia preparada durante o jogo vale, portanto, enquanto a gravação está no site, se houver espaço. | `test_local_preview_is_reused_for_two_days_after_it_was_made` |
| Primeiro acesso após 24 h | Usa a prévia já guardada. Se ela não existir mais, o bloco de 30 s é gerado de novo a partir do original, só quando alguém o abre. | `idades.py` |
| Acessos seguintes | Usam o mesmo arquivo, para qualquer visitante, por até 48 h desde a geração. | `test_many_visitors_of_an_old_block_encode_and_upload_it_once` |
| R2 até 24 h | O objeto é apagado quando a gravação completa 24 h. | `test_hot_cold_reuse_and_cap` |
| R2 de 24 a 48 h | O bloco aberto é enviado na hora e fica 15 minutos, nunca além das 48 h. Um novo acesso depois disso envia outra vez o arquivo local, sem gerar de novo. | `test_old_blocks_leave_r2_after_fifteen_minutes_and_reuse_the_local_file` |
| Miniaturas | Mesma regra da prévia local: geradas uma vez, guardadas 48 h. Não vão ao R2. | `test_filmstrips.py` |
| Pedidos simultâneos iguais | Uma geração e um envio, qualquer que seja o número de pessoas. | mesmo teste, com 8 ao mesmo tempo |

### O R2 pode crescer sem controle?

Não. O envio de prévias tem uma via única de 3 Mbps e cada bloco antigo sai em 15 minutos, então blocos antigos nunca passam de cerca de 340 MB ao mesmo tempo. Acima disso há o teto de 9 GB para prévias, conferido antes de cada envio. Quando ele é atingido, o bloco é entregue pelo servidor local. O número de operações também é limitado: no máximo quatro envios por hora para um mesmo bloco.

### Prioridades

Gerar prévia usa uma vaga de vídeo por vez, e as exportações têm a outra. As miniaturas não usam vaga. A gravação é outro processo, com prioridade maior.

## Corrigido nesta etapa

A hora que está completando 48 h começava em um segundo diferente para cada visitante, porque o catálogo era cortado no instante exato do acesso. Isso existia antes desta etapa e tinha dois efeitos:

- cada pessoa pedia blocos em uma divisão própria, e nenhum era reaproveitado;
- o primeiro bloco vencia cerca de um segundo depois de listado, e abrir essa hora podia dar erro.

Agora a lista começa em uma marca de 30 s que ainda vale por pelo menos um minuto. A lista deixa de mostrar de 60 a 90 segundos que já estavam saindo; **o limite de 48 h aplicado às requisições não mudou**.

## Aviso ao cliente

Ao abrir gravação com mais de 24 h, aparece abaixo da régua, no estilo das dicas existentes, o texto aprovado. Não bloqueia, não pede confirmação e não faz requisição: usa os horários que a página já tem.

Nas duas últimas horas, uma segunda frase informa a saída: "Ela começa a sair do site às 20:15. Faça seu pedido antes desse horário." Nos últimos cinco minutos: "Ela está saindo do site. Faça seu pedido o quanto antes." O texto dessa segunda frase é sugestão nossa e pode ser trocado em `frontend/src/timeline.mjs`.

## O que acontece quando a gravação completa 48 horas durante o uso

Tolerância de 15 minutos aprovada pelo responsável em 31/12/2026.

| Situação do cliente | O que ocorre |
|---|---|
| Chega depois das 48 h | Não vê o trecho na lista. Prévia, preço e pedido são recusados: "Esta gravação já saiu do site. Escolha outro horário." |
| Já editava aquela hora antes das 48 h | Continua vendo, cortando, calculando preço e criando o pedido por mais 15 minutos, com o tempo restante na tela. |
| Recarrega a página ou reabre a aba durante a tolerância | O carrinho continua valendo até o mesmo horário. O prazo não recomeça. |
| Passaram os 15 minutos | Tudo é recusado, como para um visitante novo. |
| Pedido já criado, inclusive na tolerância | Segue a própria validade: 30 minutos para pagar. |
| Pago, exportando ou pronto | **Não é afetado.** A limpeza protege o original, a exportação o lê e o download vale 2 h. |

### Como a autorização funciona

Cada prévia entregue traz um passe assinado pelo servidor (HMAC) com quadra, hora de relógio e momento da emissão. A página guarda o primeiro passe de cada hora na sessão da aba e o envia no cabeçalho `X-Edit-Pass`. Para um trecho que já completou 48 h, o servidor exige:

1. assinatura válida, para a mesma quadra e a mesma hora;
2. passe emitido **antes** de aquele ponto da gravação completar 48 h;
3. no máximo 15 minutos depois desse limite.

Os dois prazos são calculados pelo horário da gravação. Por isso não há o que renovar: um passe mais novo cobre menos, nunca mais. O limite é por ponto do vídeo, então numa hora que está saindo cada trecho tem o seu.

Nada é guardado no banco, não há cadastro e o passe não contém dado pessoal. A lista de horários e o R2 não mudam: trecho expirado não volta a ser listado nem enviado ao R2, sai do servidor local.

Limites conhecidos:
- quem copiar o próprio passe para outra pessoa dá a ela, no máximo, o que resta dos mesmos 15 minutos daquela hora;
- reiniciar a API invalida os passes, e volta a valer o limite de 48 h;
- miniaturas ainda não carregadas não aparecem durante a tolerância; o vídeo e o corte funcionam;
- o corte precisa começar dentro do prazo. Como o vídeo é entregue em blocos de 30 s, a imagem de um trecho pode deixar de abrir até 30 s antes do prazo do corte.

Testes: `tests/test_old_recordings.py` (expiração, renovação, outra quadra, outra hora, passe falsificado ou danificado, passe de outro servidor), `editPass.test.mjs`, `antigas.py` (navegador) e `idades.py`.

## Cache local de 48 horas

Aprovado em 31/12/2026. Antes, toda gravação que passava de 24 h precisava ser gerada de novo no primeiro acesso.

- **Espaço:** um fim de semana inteiro tem 8.640 blocos de cerca de 1,9 MB, por volta de 17 GB, contra os 19,3 GB de `ARENA_PREVIEW_CACHE_MAX_MIB=18432`. O orçamento não mudou. Sem essa variável, o padrão é 2 GB, e o cache guarda bem menos que 48 h.
- **Quando falta espaço**, saem nesta ordem: prévias vencidas, as com mais de 24 h e, só para atender um visitante, as recentes menos usadas. As usadas nos últimos 15 minutos nunca saem. O segundo dia, portanto, não tira lugar do dia atual nem interrompe a preparação antecipada.
- **Disco com menos de 10 GB livres:** as prévias com mais de 24 h são descartadas, mesmo com o orçamento folgado.
- **Entre limpezas:** a manutenção diária apaga as vencidas. Se o limite for atingido antes dela, a própria API libera espaço.
- **Índice de reaproveitamento:** passou de 8.192 para 16.384 itens; com o valor antigo, parte do fim de semana ficaria em disco sem poder ser reutilizada.
- **O R2 não mudou:** o objeto quente sai quando a gravação completa 24 h; depois disso, só sob demanda, por 15 minutos. A prévia antiga guardada aqui não é reenviada por conta própria. Os endereços assinados continuam limitados a 24 h.
