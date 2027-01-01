# Entrega de mídia pelo servidor da arena

Vale só para vídeo servido pelo computador da arena. O que o R2 entrega não passa por estes limites. Valores e como mudá-los: [configuracao.md](configuracao.md#banda-de-envio).

| | Prévias | Compras |
|---|---:|---:|
| Transferências ao mesmo tempo | 8 | 5 |
| … por pessoa (visita) ou pedido | 2 | 3 |
| Banda por transferência | 3 Mbps | 10 Mbps |
| Banda total, prévias e compras somadas | 28 Mbps; até 36 com o R2 parado | a mesma |

- **Sem vaga**, a transferência espera até 4 s e recebe 503 com `Retry-After`; a página tenta de novo.
- **Divisão justa.** Cada visita recebe um cookie de sessão aleatório (`arena_visita`), sem cadastro nem dado pessoal, que some ao fechar o navegador e nunca é gravado. Abas do mesmo navegador contam como uma pessoa; celulares diferentes no mesmo Wi-Fi, não. Sem cookie, conta o endereço. Compras contam por pedido.
- **Abuso.** Quem forja muitos cookies passa por várias pessoas; o teto total e os limites de requisições continuam valendo.
- Cancelar ou fechar a página libera o lugar quando a desconexão chega à API. Um proxy pode atrasar isso.
- O teto conta o conteúdo dos vídeos. Cabeçalhos, túnel e retransmissões saem da margem livre.
- `Content-Length`, `Content-Range`, ETag e autorizações são preservados.
- Os contadores valem para **um** processo da API. Não aumentar `--workers`.

O painel mostra bytes entregues, transferências ativas, interrompidas e a banda dos últimos cinco segundos, sem IP, e-mail ou token. Fonte: `storage/.media-delivery.json`; totais diários em `.usage.json` ([admin-dashboard.md](admin-dashboard.md)).
