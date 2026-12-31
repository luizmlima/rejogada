# Gravações entre 24 e 48 horas

Levantamento de 31/12/2026. A primeira parte descreve o que o sistema faz hoje; a última traz propostas que **ainda não foram implementadas** e dependem de decisão.

## Como funciona hoje

| Item | Comportamento | Conferido por |
|---|---|---|
| Vídeo original | Fica no servidor por 7 dias. Entre 24 e 48 h está sempre disponível para gerar prévias e exportar. | `storage_manager.py` |
| Prévia no servidor | Vale 24 h **desde que foi gerada**, não desde a gravação. A prévia preparada durante o jogo vence, portanto, quando a gravação completa 24 h. | `test_local_preview_is_reused_for_a_day_after_it_was_made` |
| Primeiro acesso após 24 h | O bloco de 30 s é gerado de novo a partir do original, só quando alguém o abre. Nada é preparado com antecedência. | `idades.py` |
| Acessos seguintes | Usam o mesmo arquivo por mais 24 h, para qualquer visitante. | `test_many_visitors_of_an_old_block_encode_and_upload_it_once` |
| R2 até 24 h | O objeto é apagado quando a gravação completa 24 h. | `test_hot_cold_reuse_and_cap` |
| R2 de 24 a 48 h | O bloco aberto é enviado na hora e fica 15 minutos, nunca além das 48 h. Um novo acesso depois disso envia outra vez o arquivo local, sem gerar de novo. | `test_old_blocks_leave_r2_after_fifteen_minutes_and_reuse_the_local_file` |
| Miniaturas | Mesma regra da prévia local: geradas uma vez, guardadas 24 h. Não vão ao R2. | `test_filmstrips.py` |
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

| Situação do cliente | O que ocorre hoje |
|---|---|
| Assistindo | O que já carregou continua tocando. Novos blocos daquele trecho são recusados e o player mostra erro. O corte é por segundo: o restante da hora continua disponível. |
| Com jogada no carrinho, sem pedido | Preço e pedido são recusados: "Este horário ou trecho não está disponível". Não há cobrança. A tela ainda oferece "Tentar envio", que não vai funcionar. |
| Pedido criado, sem pagar | **Não é afetado.** Continua valendo pelos 30 minutos normais para pagar. |
| Aguardando confirmação do Pix | **Não é afetado.** O pedido guarda o trecho, e a limpeza protege o original enquanto o pedido estiver aberto. |
| Pago, exportando ou pronto | **Não é afetado.** A exportação lê o original e o download vale 2 h. |

Conferido em `test_leaving_the_window_blocks_new_access_but_not_an_existing_purchase` e, no navegador, em `antigas.py`. O único prejudicado é quem está editando e ainda não criou o pedido.

## Propostas para decisão

### 1. Tolerância de 15 minutos para quem já estava editando

- **Regra atual:** 48 horas exatas para ver, calcular preço e criar pedido.
- **Proposta:** quem abriu a hora antes do limite pode terminar a edição e criar o pedido até 48 h 15 min depois da gravação.
- **Como:** ao listar uma hora que ainda está no prazo, o servidor entrega junto um código assinado, com quadra, hora e vencimento fixo. Prévia, preço e pedido aceitariam o código somente para aquela hora.
- **Sem renovação:** o vencimento é calculado pelo horário da gravação, não pelo do acesso. Recarregar a página não o estende, e após 48 h nenhum código novo é emitido.
- **Sem novo acesso público:** a lista continua cortada em 48 h. Quem repassar o próprio código dá, no máximo, os mesmos 15 minutos daquela hora.
- **O que muda:** o limite comercial passa, na prática, a 48 h 15 min para quem já estava na página. Não exige guardar sessão, banco ou cadastro. Reiniciar a API invalida os códigos em uso, como já acontece com os links de prévia.
- **Junto:** trocar a mensagem do carrinho vencido para "Esta gravação saiu do site" e retirar "Tentar envio" nesse caso.

Recomendo aprovar: o ganho aparece justamente para quem está prestes a comprar, e o código a acrescentar é pequeno.

### 2. Guardar as prévias locais por 48 horas

Hoje toda gravação que passa de 24 h precisa ser gerada de novo no primeiro acesso, embora o arquivo tenha existido até pouco antes. Guardar a prévia local até a gravação completar 48 h eliminaria essa espera e esse processamento. No pior fim de semana seriam cerca de 17 GB, contra os 19,3 GB já configurados para esse cache (`ARENA_PREVIEW_CACHE_MAX_MIB=18432`); se faltar espaço, as menos usadas já são descartadas. O R2 não mudaria.

É uma mudança de retenção, por isso não foi feita. Recomendo aprovar depois de confirmar o espaço livre no disco da arena.
