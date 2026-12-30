# Expiração de pedidos e cobranças

Regra vigente desde a fase 1/2 de robustez (dezembro de 2026). Substitui o prazo único das 04:00.

- **Pedido sem Pix:** expira 30 minutos após a criação (`UNPAID_WINDOW`). O prazo é fixo e não depende da manutenção. A API e o painel derivam o estado no instante do prazo; a gravação do estado ocorre na manutenção ou quando o limite de pedidos abertos é atingido.
- **Pedido com cobrança criada ou resultado incerto (`payment_hold=1`):** nunca expira pelo relógio local. O Pix é solicitado com validade de 30 minutos (`PT30M`) contada do início da cobrança, mesmo que o pedido tenha sido criado antes. Vencida a validade, o sistema consulta o provedor, solicita o cancelamento e só libera o pedido depois de uma nova consulta verificada. Uma aprovação tardia prevalece.
- **Criação do pedido:** com Pix ativo, o pedido só é criado quando o cliente toca em "Pagar com Pix". O mesmo toque cria o pedido e solicita a cobrança. Uma falha entre as duas etapas mantém o mesmo pedido e o mesmo token; repetir não cria segunda cobrança. A exportação antecipada e o upload privado continuam começando após a criação confirmada do Pix, e nenhum arquivo é liberado antes da aprovação verificada.
- **Resultado incerto:** qualquer falha depois de registrada a intenção (inclusive resposta truncada) passa para conciliação sem reiniciar o serviço e sem novo POST. A busca é feita pela referência do pedido.
- **Limites de pedidos abertos:** 300 no total e 60 por origem. A origem fica apenas em memória, não é gravada nem registrada em log, e é zerada ao reiniciar. Pedidos pagos ou expirados liberam a vaga.
- A expiração preserva ID, seleção, valor e data. Pedidos pagos, em processamento ou com falha após pagamento não perdem a proteção das gravações. A retenção dos originais (sete dias), a consulta pública (48 horas) e o download (duas horas) não mudaram.
- `payment_expires_at` é o prazo para iniciar o pagamento; a validade do QR vem da cobrança; `download_expires_at` é o prazo de download. O painel não soma pedidos expirados como receita.
