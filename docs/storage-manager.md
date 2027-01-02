# Retenção em disco

O que é apagado, quando, e o que nunca é. A execução diária está em [maintenance.md](maintenance.md); os prazos dos pedidos sem pagamento, em [pending-payment-expiry.md](pending-payment-expiry.md).

## Como roda

O serviço `arena-maintenance` inicia com o servidor e aplica as regras sozinho, sem parar os demais serviços:

- **uma vez por dia**, às 04h por padrão, com novas tentativas até 15 minutos antes da abertura. Antes de apagar, faz uma cópia verificada do banco; sem ela, nada é apagado;
- **a cada 30 segundos**, apenas para vídeos comprados cujo prazo de 2 horas terminou.

A limpeza usa uma trava exclusiva do armazenamento. Se houver gravação, download ou exportação em andamento, ela espera e tenta de novo. A trava vale só entre os programas do Rejogada, em disco local do Linux: não protege contra programas externos nem versões antigas.

## Regras

| O quê | Quando pode ser apagado |
|---|---|
| Gravação original | 7 dias depois do último trecho da sessão. A sessão sai inteira, então alguns trechos ficam um pouco mais |
| Gravação secundária (substream, hoje desligada) | 48 horas |
| Gravação danificada ou incompleta | mesmos prazos, contados da última alteração, só se estiver parada há mais de uma hora |
| Prévias e miniaturas locais | 48 horas. Com o espaço de prévias cheio, podem sair antes ([maintenance.md](maintenance.md#preview-cache)) |
| Vídeo comprado | 2 horas depois de ficar pronto |
| Sobras de exportação ou prévia interrompida | mais de uma hora sem alteração |
| Cópias diárias do banco | ficam as 14 mais recentes; as manuais nunca são apagadas |

**Nunca são apagados:** o banco de pedidos, arquivos desconhecidos, links simbólicos e gravações necessárias a um pedido pago e não entregue, com cobrança em aberto ou em conciliação. Banco ausente ou pedido ilegível interrompe a limpeza inteira.

O R2 tem regras próprias ([r2-piloto.md](r2-piloto.md)).

## Conferir sem apagar

Com a arena fechada, lista o que sairia e o espaço livre:

```sh
.venv/bin/python -m recorder.storage_manager
```

`--apply` apaga o que foi listado e `--days` troca os 7 dias. São para testes locais: em produção, deixe o serviço trabalhar e não encurte o prazo.

## Limites conhecidos

- Não há limpeza de emergência quando o disco enche. Abaixo da reserva configurada, a gravação para e tenta de novo; o painel avisa a partir de 80% de ocupação.
- Confere se o vídeo comprado existe e não está vazio, não se está íntegro.
- Pedidos, aceites e atendimentos não têm prazo de exclusão; a decisão está no [roadmap](project-status.md#roadmap-até-a-abertura).
