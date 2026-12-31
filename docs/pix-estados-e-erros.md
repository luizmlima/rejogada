# Pix: estados e erros do Mercado Pago

Fontes oficiais, lidas em 31/12/2026: [estado da order](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/status/order-status), [estado da transação](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/status/transaction-status), [erros da API](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/integration-errors/api), [motivos de recusa](https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/improve-payment-approval/reasons-for-rejection).

## Estados da cobrança

| Order / transação | Significado | O que a Rejogada faz |
|---|---|---|
| `processed/accredited` nas duas | pago | libera a exportação |
| `action_required/waiting_transfer` | aguardando o Pix | mostra o código; no prazo, consulta, cancela e consulta de novo |
| `canceled/canceled`, `canceled/expired`, `failed/expired` | encerrada | expira o pedido, se nada foi pago |
| `failed/failed` com transação `failed/*` | recusada; "não será concluída" | **corrigido:** antes ficava retido para sempre; agora expira, se nada foi pago |
| transação `expired/expired` | venceu | **corrigido**, mesma regra |
| `created`, `processing/*`, `in_review` | ainda sem resultado | mantém retido e consulta a cada minuto; agora registra o motivo |
| `processed/partially_refunded`, `refunded`, `charged_back/*` | houve dinheiro | mantém retido, para decisão de uma pessoa |

Um motivo de recusa que se aplica ao Pix é `high_risk`. O provedor avisa que ele pode ocorrer com **dois pagamentos seguidos muito parecidos** (mesmo pagador e mesmos dados) e que novas tentativas podem ficar bloqueadas por um tempo. Em testes reais, não repita compras iguais em sequência.

## Erros da API

| Resposta | Significado | Hoje | Situação |
|---|---|---|---|
| 400 ao criar (por exemplo, domínio de e-mail não aceito) | cobrança não criada | pedido retido em `review`, sem cobrança vinculada | **lacuna** |
| 401 / 403 | credencial inválida, ou conta bloqueada (`PA_UNAUTHORIZED_RESULT_FROM_POLICIES`) | nova cobrança: igual ao 400; conciliação: tenta de novo | **lacuna:** falta alerta |
| 402 `failed` ao criar | erro ao processar a transação | a busca pela referência procura a cobrança a cada minuto e a vincula, se existir | coberto quando a order existe |
| 409 `idempotency_key_already_used`, 423 `resource_locked` | a mesma chave já foi usada | não repete a criação; procura pela referência | coberto |
| 409 `order_already_canceled`, `cannot_cancel_order` | mudou antes do cancelamento | nova consulta em até um minuto | coberto |
| 429 | limite de requisições | consulta de novo em 20 a 60 s, sem ler `Retry-After` | aceitável no volume atual |
| 500, tempo esgotado, resposta truncada | resultado desconhecido | nunca cria outra; procura pela referência | coberto |

## Propostas, ainda não implementadas

Mudam o comportamento de pagamento e dependem de aprovação.

1. **Recusa definitiva na criação.** Guardar o código HTTP. Com 400, 401 ou 403 e duas buscas sem resultado, com intervalo, expirar o pedido. Hoje ele fica retido para sempre. 5xx e tempo esgotado continuam retidos.
2. **Alerta no painel.** Mostrar o último estado do provedor, a hora da consulta e o motivo da retenção, e avisar sobre 401/403.
3. **Mensagem ao cliente.** Trocar "Pedido expirado" por "O pagamento foi recusado. Nada foi cobrado", com a opção de escolher de novo.
4. **Botão "Consultar pagamento" no painel**, descrito abaixo.

### Botão "Consultar pagamento"

- O painel **não recebe a credencial** do Mercado Pago: grava uma solicitação, e a API, que já tem a credencial e a exclusividade de escrita, consulta no ciclo seguinte.
- Só faz GET e usa a transição verificada existente. Não tem "marcar como pago", "liberar" nem "estornar".
- Exige a sessão administrativa e a proteção de origem atuais, um pedido por vez e intervalo mínimo de 30 segundos.
- Registra quem pediu, quando e o resultado no histórico do pedido.

Com a correção acima, a consulta automática já resolve as recusas em cerca de um minuto; o botão serve principalmente para explicar os casos que continuam retidos.

## Consulta manual

`python -m backend.pix_live_settle --storage ... --order UUID --provider-id ORD...` consulta sem alterar nada. Com `--apply` e a API parada, atualiza o pedido conforme a resposta verificada. Nunca cria, cancela ou estorna.
