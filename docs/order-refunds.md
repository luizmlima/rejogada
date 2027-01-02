# Falhas de entrega e reembolsos

A aplicação continua em piloto protegido, com novas cobranças reais bloqueadas. As
regras abaixo valem também para o Pix de produção ([pix-producao.md](pix-producao.md)).
O sandbox continua isolado e restrito ao valor fixo de R$ 50,00. A compra permanece sem conta de cliente.

- O worker tenta exportar até três vezes. Ao esgotar as tentativas, registra a
  falha e o estado do reembolso na mesma transação SQLite.
- Para pagamentos simulados, registra um reembolso simulado, sem movimentação
  financeira. Para novos pedidos Pix do sandbox com aprovação verificada,
  enfileira o reembolso integral.
- A reconciliação do sandbox confirma primeiro a identidade e o valor do
  pagamento com GET, persiste o estado `submitted`, e só então faz o POST
  `/v1/orders/{order_id}/refund`, com chave de idempotência estável. Só marca
  `confirmed` após GET que confirme todas as devoluções do pagamento original,
  somando o valor integral. Após resposta ambígua ou interrupção, não repete o
  POST automaticamente; continua consultando e exige revisão caso não haja
  confirmação. A API do provedor real de teste ainda precisa ser homologada.
- Os originais vinculados a falhas sem resolução continuam protegidos da
  limpeza. Com reembolso confirmado/simulado deixam de ter retenção especial,
  mantendo-se a política normal de sete dias.
- Pedidos legados sem origem identificada não são reembolsados automaticamente.
  O admin autenticado pode colocá-los na fila uma única vez, sem nova cobrança.
  Pedidos em reembolso, já reembolsados ou vinculados ao sandbox não admitem essa
  ação. O limite de fila existente permanece válido.
- Exceção: se o provedor negar o pedido de reembolso sem executá-lo (401, 403, 429),
  ele volta à fila e repete a mesma chave de idempotência, no máximo cinco vezes.
  Havendo reembolso parcial ou contestação, nada é enviado; ver
  [estados e erros](pix-estados-e-erros.md).
- O painel mostra reembolsos de teste, falhas sem resolução, detalhes da
  conciliação e eventos recentes. Nenhum código de recuperação ou credencial
  é exibido ao administrador. Os valores históricos continuam brutos e simulados.
- A migração SQLite é aditiva. Não muda preços, prazos públicos, links de compra,
  gravação ou configurações de rede. Não é necessário configurar tokens.

Referência do provedor:
https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/refunds-cancellations

O estorno real feito pelo operador em dezembro foi reconhecido no banco. O reembolso **automático**
com dinheiro real ainda não foi testado e exige autorização própria
([roadmap](project-status.md#5-preparação-da-abertura)). Não substituir dados obrigatórios do pagador
por valores fictícios em produção.
