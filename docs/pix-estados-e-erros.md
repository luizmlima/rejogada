# Pix: estados e erros do Mercado Pago

Fontes oficiais, lidas em 31/12/2026: [estado da order](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/status/order-status), [estado da transação](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/status/transaction-status), [erros da API](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/integration-errors/api), [motivos de recusa](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/improve-payment-approval/reasons-for-rejection).

**Princípio:** um pedido só é encerrado sozinho com prova de que não há dinheiro nem entrega pendente. Resultado desconhecido nunca encerra. Toda decisão vem de um GET autenticado que confere conta, aplicação, referência e valor; o conteúdo do webhook só acelera a consulta.

## Estados da cobrança

| Order / transação | Significado | Pedido | Painel |
|---|---|---|---|
| `processed/accredited` nas duas | pago | segue para a exportação | — |
| `action_required/waiting_transfer` | aguardando o Pix | mostra o código; vencido, consulta, cancela e consulta de novo | — |
| `failed/failed` com transação `failed/*` | recusado, definitivo | encerra e libera a retenção, se nada foi pago | Pagamento recusado, com o motivo |
| `canceled/*`, `failed/expired`, `expired/expired` | cancelado ou vencido | encerra, se nada foi pago | Pix vencido ou cancelado |
| `created`, `processing/*`, `in_review` | em análise ou processamento | retido; consultas progressivas | Pagamento em análise |
| `refunded` com devolução integral conferida, antes da entrega | pago e devolvido | encerra, sem novo reembolso | Reembolsado |
| `refunded` integral, depois de pago | devolvido por fora | revoga a entrega e registra o reembolso | Reembolsado |
| `partially_refunded` | devolução parcial | não pago: retido. Entregue: entrega mantida. Nunca envia outro reembolso | Reembolso parcial, exige ação |
| `charged_back/*` | contestação | igual ao parcial | Pagamento contestado, exige ação |
| valor recebido sem aprovação | divergência | retido | Valor recebido sem confirmação, exige ação |
| qualquer outro | sem regra | retido; motivo no log | Pendente de conciliação |

`high_risk` pode ocorrer com **dois pagamentos seguidos muito parecidos**. Em testes reais, não repita compras iguais em sequência.

## Erros da API

| Resposta | O que se sabe | Tratamento |
|---|---|---|
| 400, 401 ou 403 **na criação** | a cobrança não foi criada | encerra depois de duas buscas pela referência, vazias e com pelo menos um minuto de intervalo. O cliente lê que nada foi cobrado |
| 402, 409, 423, 429, 5xx, tempo esgotado ou resposta truncada na criação | pode existir cobrança | retido; nunca repete a criação; procura pela referência |
| 401; ou dois 403 seguidos | credencial ou conta com problema | pausa geral de 1 a 5 min, alerta no painel, novas cobranças recusadas antes de criar qualquer pendência |
| 429 | limite do provedor | pausa geral pelo `Retry-After` (até 1 h) ou de 30 s a 15 min. Nem webhook nem painel furam a pausa |
| três falhas seguidas de rede ou 5xx | provedor fora do ar | pausa de 10 s a 2 min, com alerta. Um webhook autêntico retoma na hora |
| 400, 404, 409, 423 ou um 403 isolado em consulta | problema daquela cobrança | não afeta as demais; retido |
| 401, 403, 429 no reembolso | não executado | volta à fila e repete com a mesma chave, no máximo cinco vezes; depois, revisão |
| 409, 5xx ou tempo esgotado no reembolso | pode ter sido executado | nunca reenvia; só consulta |

## Webhooks

| Situação | Tratamento |
|---|---|
| Duplicado | agrupado em uma única consulta |
| Atrasado ou fora de ordem | o estado atual vem do GET, não do evento |
| Sem resposta do provedor na hora | mantido e repetido, até dez vezes |
| Aprovação depois do encerramento local | verificada, o pedido é retomado e entregue. Se a exportação falhar, vale o reembolso automático já existente |
| Outra movimentação depois do encerramento | o pedido volta a ficar protegido e aparece no painel |
| Estorno ou contestação dias depois da entrega | consultado pelo webhook. Sem webhook, a verificação periódica só cobre as duas horas de download |

## Frequência das consultas

Nenhum intervalo ficou menor. Cobrança recente: a cada ciclo; com mais de dez minutos: 20 s; em revisão: 60 s. Depois de quatro respostas iguais e inconclusivas, o intervalo dobra até 15 min: um pedido em análise passa de 60 para cerca de 8 consultas na primeira hora. As pausas têm variação aleatória de até 20%.

## Botão "Consultar pagamento"

- Aparece só em pedidos com cobrança real em aberto, reembolso pendente ou alerta.
- O painel **não recebe a credencial**: grava a solicitação em `payment_checks`, e a API consulta no ciclo seguinte, em cerca de 5 a 10 segundos.
- Só faz GET. Não cria, cancela, reembolsa nem aceita um estado informado pelo administrador.
- Uma consulta por pedido de cada vez, intervalo mínimo de 30 s e no máximo dez por minuto no total.
- Exige sessão e origem válidas. O histórico registra o pedido do administrador e o resultado.
- Se a API não responder em dois minutos, o painel avisa e aceita nova tentativa.

## Pode algum pedido ficar preso?

| Situação | Como termina |
|---|---|
| Recusado, cancelado, vencido, devolvido | sozinho |
| Criação negada (400, 401, 403) | sozinho, em pouco mais de um minuto |
| Criação com resultado desconhecido e nenhuma cobrança encontrada | **por decisão:** depois de 24 h, o administrador usa "Consultar pagamento"; uma nova busca vazia encerra. O QR Code nunca chegou a ser exibido |
| O mesmo caso, com mais de 29 dias | a busca não cobre o período. Conferir no Mercado Pago e usar a consulta manual abaixo |
| Em análise por muito tempo | quando o provedor concluir; aparece no painel após 35 min |
| Reembolso parcial, contestação ou divergência | pessoa, na conta do Mercado Pago. O alerta sai com a devolução integral ou a normalização; em pedidos entregues, também sai da tela inicial após 30 dias |

A manutenção diária continua sem tocar em pedidos com `payment_hold=1`; pedidos pagos e não entregues continuam protegidos.

## Dados gravados

Duas tabelas novas: `payment_checks` (última conclusão, motivo em palavras fixas, horários e solicitações) e `provider_health` (alerta do provedor, apagado ao normalizar ou reiniciar a API). Não guardam e-mail, código Pix, link ou texto do provedor. Versões anteriores as ignoram, então voltar atrás não exige mudança no banco.

## Depende da API real

Tudo acima foi testado com respostas simuladas. Falta confirmar no Mercado Pago: o formato da busca por referência sem resultado; os códigos HTTP realmente devolvidos na criação negada; a presença de `Retry-After` no 429; se contestações de Pix chegam como `charged_back` ou como devolução; e se os webhooks de estorno e contestação estão habilitados na aplicação. Se algum formato for diferente, o pedido fica retido, não é liberado.

## Consulta manual

`python -m backend.pix_live_settle --storage ... --order UUID --provider-id ORD...` consulta sem alterar nada. Com `--apply` e a API parada, atualiza o pedido conforme a resposta verificada. Nunca cria, cancela ou estorna.

## Incorporação

`cd1f691` corrige só a recusa e aplica-se sozinho sobre `12f6a5e`. Os commits seguintes dependem dele e do painel novo, e entram com a versão final. Ao atualizar, reinicie a **API e o painel**. Player, miniaturas, vídeo, cache, limites e scripts do benchmark não mudaram.
