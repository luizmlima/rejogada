# Pacote 3 — entrega de mídia e telemetria

O piloto mantém o servidor, gravações, processamento e exportações locais. Os limites abaixo são aplicados a corpos de respostas de vídeo HTTP 200/206 na API de um único worker. Não são limites de visitantes ou de bytes por mês, nem garantia de conformidade contratual com o Cloudflare.

| Categoria | Transferências HTTP concorrentes | Teto agregado (Mbps) | Teto por resposta (Mbps) |
| --- | ---: | ---: | ---: |
| Prévias | 8 | 24 | 3 |
| Downloads comprados | 5 | 50 | 10 |

Somados, os tetos iniciais são 74 Mbps de payload, deixando 26 Mbps nominais em um link de 100 Mbps. O tráfego real inclui protocolos, retransmissões e outros serviços. A banda por resposta não é por usuário; navegadores podem fazer diversas solicitações Range. As filas de geração de prévias, cotação, pedidos e o limite global de requisições continuam existentes. Sem vaga, a transferência espera até 4 s e só então recebe 503/Retry-After; não há fila ilimitada. `ARENA_MEDIA_TOTAL_MBPS`, opcional, limita prévias e compras somadas ([banda-e-upload.md](banda-e-upload.md)). O download gerenciado retenta até três respostas 503 com Retry-After explícito de até dez segundos, sem reiniciar os bytes já escritos. O download nativo continua dependendo do comportamento do navegador.

Os limites podem ser ajustados em `/etc/arena-replay/pilot.env` com `ARENA_MEDIA_PREVIEW_MBPS`, `ARENA_MEDIA_DOWNLOAD_MBPS`, `ARENA_MEDIA_PREVIEW_STREAM_MBPS`, `ARENA_MEDIA_DOWNLOAD_STREAM_MBPS` (inteiros positivos de 1 a 1000). Os valores padrão dispensam alterações nesse arquivo. Reiniciar a API aplica mudanças e zera os contadores. Não aumentar a soma sem medir o upload real. O middleware preserva o `Content-Length`, o `Content-Range`, o ETag e os controles de acesso; interrompe a resposta quando a desconexão chega ao ASGI. Um proxy pode manter a conexão de origem mesmo após a saída do cliente. A API usa um único worker; não multiplicar workers sem um limitador compartilhado.

O painel administrativo privado mostra bytes entregues ao servidor ASGI desde o início do processo, transferências ativas, respostas interrompidas e taxa média dos últimos cinco segundos de coleta. O painel atualiza a cada 15 segundos e trata dados com mais de 20 segundos como indisponíveis. Não são bytes confirmados pelo celular nem medições do link, e não há coleta de IP, e-mail ou token na telemetria. O arquivo `.media-delivery.json` é um snapshot local atômico, não um histórico de faturamento. Os totais diários agregados ficam em `.usage.json` (ver admin-dashboard.md).

A política existente de rate limit por peer permanece; atrás do túnel, conexões podem compartilhar o IP de loopback. Não confiar em cabeçalhos de IP arbitrários. A meta de 30 espectadores contínuos não está homologada: revisar admissão, identidade de cliente confiável e desempenho com câmeras reais. O HLS e miniaturas ainda não fazem parte deste pacote.

Validação local de middleware ASGI em memória: oito prévias e cinco downloads de 1 MB em paralelo, 13 MB recebidos corretamente; em uma execução, prévias concluídas em 3,20 s (19,99 Mbps agregados), downloads em 1,05 s (38,24 Mbps agregados), health respondeu em 0,95 ms durante a carga. Não é um teste de rede, disco, câmera, GPU ou Cloudflare.
