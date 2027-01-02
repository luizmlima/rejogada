# Pix de produção — homologação privada

Esta integração usa Checkout Transparente / Orders (`/v1/orders`), não Payments legacy.
O Pix é criado com preço confirmado pelo backend e e-mail do comprador (exigido pelo provedor).
Não há cadastro na Rejogada. O e-mail não é guardado no banco nem no navegador: é enviado ao Mercado Pago por HTTPS,
e o banco fica só com um resumo com chave, para a [recuperação](recuperacao-por-email.md). Não logar corpo, QR, cabeçalhos, e-mail ou Access Token.

## Ativação em duas fases

1. Preservar o Cloudflare Access para todo o site. Não tornar o bucket R2 público.
2. Executar a suíte de testes sem credenciais exportadas e compilar o frontend.
3. No arquivo `/etc/arena-replay/mercadopago.env` (root:root, 0600), manter os segredos já configurados:

```ini
ARENA_MP_ACCESS_TOKEN=...
ARENA_MP_APPLICATION_ID=...
ARENA_MP_WEBHOOK_SECRET=...
ARENA_MP_USER_ID=...  # ID confirmado por consulta autenticada à conta, sem comentário inline no arquivo real
ARENA_MP_MODE=production
ARENA_MP_ACCEPT_NEW=0
ARENA_MP_MAX_CENTS=250
ARENA_TEST_PAYMENTS=0
ARENA_PUBLIC_MODE=0
```

`ARENA_PUBLIC_MODE=1` é a antiga opção somente de consulta, que bloqueia checkout;
não é o modo comercial. Não ativá-la para este teste. `ARENA_MP_MODE` ausente ou `disabled`
não habilita Pix real. `ARENA_MP_ACCEPT_NEW=0` bloqueia novas cobranças, mas mantém
conciliação de pagamentos anteriores, estornos e autenticação de webhooks. Não desligar
inteiramente o modo de produção se existirem pagamentos reais pendentes.
`ARENA_MP_MAX_CENTS=250` é um limite por pedido da homologação, não um limite financeiro global.
Ele precisa ser revisto antes da abertura ([como](preparacao-operacional.md#8-limite-por-pedido)).

Enquanto os Termos e a Política forem preliminares, o servidor recusa cobranças novas mesmo com
`ARENA_MP_ACCEPT_NEW=1` ([termos-e-atendimento.md](termos-e-atendimento.md)). O passo 9 só funciona
depois da aprovação deles.

4. Instalar o drop-in `90-mercadopago.conf.example` como `/etc/systemd/system/arena-api.service.d/90-mercadopago.conf`, executar `daemon-reload` e reiniciar API/admin.
5. Confirmar `GET http://127.0.0.1:8000/api/checkout/config`: `test_payments=false`, `pix_production=true`, `pix_accept_new=false`, `pix_max_cents=250`.
6. Um POST sem assinatura para `/api/pix/webhook` deve devolver 401. Apenas então salvar
   o `Public path overrides` do Cloudflare Access para o caminho exato `/api/pix/webhook`.
   Não usar wildcard, não retirar a política de desenvolvimento.
7. Confirmar externamente que `/` ainda exige Cloudflare Access e que POST sem assinatura
   no caminho do webhook retorna 401 da API (sem redirecionamento para login).
8. Simular uma notificação de Order pelo painel Mercado Pago e confirmar 200 e log de notificação autenticada.
   Notificação não autoriza exportação; os dados são verificados por GET autenticado.
9. Só depois abrir o piloto de cobrança com `ARENA_MP_ACCEPT_NEW=1` e reiniciar a API.
   Usar uma gravação sintética recente de 30 s e um comprador autorizado. Conferir recebedor e
   R$ 2,50 no aplicativo bancário antes do Pix. Realizar apenas um pagamento conscientemente.
10. Verificar a liberação do vídeo, recuperação e download R2, registrar evidências e fechar a
    admissão de novas cobranças (`ARENA_MP_ACCEPT_NEW=0`) até a auditoria. Confirmar estorno total
    pelo painel Mercado Pago e sua conciliação pelo servidor. Testar a solicitação automática de
    estorno em piloto separado e autorizado; os testes locais só simulam a API.

## Regras e recuperação

- Registro `pix_live` isolado de `pix_sandbox`; pedidos reais recebem `payment_source=pix_live`.
- O UUID do pedido é a chave estável de idempotência na criação. A intenção e a retenção da fonte
  são persistidas antes do POST. Após resultado incerto, não recriar a cobrança.
- A leitura autenticada confirma referência local, ID do pedido, ID do pagamento, vendedor,
  aplicação, Brasil, moeda, meio Pix e valor integral efetivamente pago. O corpo do webhook
  não é fonte de aprovação. A assinatura HMAC valida timestamp, request-id e data.id.
- O pagamento Pix tem validade solicitada de 30 minutos, contada do início da cobrança. Não há mais
  limite às 04h: vencido o prazo, o sistema consulta o provedor antes de encerrar
  ([regras](pending-payment-expiry.md)).
  As preparações privadas continuam com TTL de 15 minutos. A retenção dos originais durante
  conciliação evita perda da fonte quando a resposta do provedor é incerta.
- O GET de conciliação continua mesmo sem webhook. Intenções sem ID podem ser recuperadas
  por notificação autenticada ou pesquisa exata da referência com resultado único, seguida de GET
  individual. Zero ou múltiplos resultados não liberam a retenção nem geram novo POST.
- O vídeo só fica acessível após aprovação e finalização. A janela de download continua de 2h.
- Falhas definitivas de exportação geram pedido de reembolso total na fila durável;
  a prova de estorno deve ser obtida por GET. Após resultado incerto de POST, não repetir às cegas.
- Um estorno total confirmado para pedido ainda ativo bloqueia novos downloads. URLs assinadas
  R2 emitidas anteriormente podem continuar válidas até expirarem; arquivos baixados não podem
  ser recolhidos. Estornos externos fora da janela ativa exigem conciliação administrativa.
- Painel separa Pix real bruto, teste/legado e reembolsos. Não é extrato contábil, não calcula taxas.
- Solicitações pendentes sem confirmação, respostas incompatíveis, estornos parciais e disputas
  exigem análise manual; não forçar estado `paid`, não alterar IDs ou apagar banco.

Estados, erros e pontos em aberto: [pix-estados-e-erros.md](pix-estados-e-erros.md).

## Recuperação manual (somente consulta ao provedor)

Com `arena-api` parado e sem trabalho real em andamento, usar `python -m backend.pix_live_recover`
com o ambiente de produção carregado de modo seguro. `--bind-order UUID --provider-id ORD...`
permite recuperar uma intenção existente sem gerar cobrança, somente após validação completa do GET.
Nunca apagar retenções ou criar novamente um pedido com resposta ambígua por conveniência.

## Referências

- https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-integration/websites/pix
- https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/notifications
- https://www.mercadopago.com.br/developers/pt/reference/online-payments/checkout-api/get-order/get
- https://www.mercadopago.com.br/developers/pt/docs/checkout-api-orders/payment-management/refunds-cancellations

A aprovação dos testes com respostas simuladas não substitui um Pix real, o estorno real,
a auditoria final de segurança, o teste com câmeras físicas ou a conformidade de privacidade.
