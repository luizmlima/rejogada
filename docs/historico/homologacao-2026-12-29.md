# Evidências de homologação — 29/12/2026

Resumo de relatórios e confirmações do operador; não contém dados de pagador, segredos nem URLs assinadas.

| Rodada | Clientes/compras concorrentes | Prévia média | Espera após Pix | Erros/resultado |
|---|---:|---:|---:|---|
| R2 cargas | 4/1 | 3,37s | 10,35s | zero |
| R2 cargas | 8/2 | 3,31s | 15,09s | zero |
| R2 concorrência corrigida | 16/4 | 4,29s | 39,83s | zero |
| Exportações paralelas | 16/4 | 8,04s | 3,35s | 3 HTTP 503; review |
| Upload equilibrado | 16/4 | 3,96s | 3,03s | 3 HTTP 503; review |

Na rodada equilibrada: 28/28 compras concluídas, P95 das prévias 15,34s, 78,9% das prévias pelo R2, 20/28 compras enviadas ao R2 durante a rodada, 0/28 primeiras transferências de compras pelo R2. CPU média 21,49%, pico de temperatura 81°C, 139 operações VAAPI e zero interrupções de gravação observadas nas amostras. Limite nominal de 3 Mbps para prévias, 5 Mbps para compras. Cada vídeo de aproximadamente 23 MB requer aproximadamente 37s de upload a 5 Mbps, sem overhead. Fallback local é intencional; não equivale a uma prova de capacidade WAN comercial.

A causa dos 503 anteriores não pode ser determinada: o relatório guardou apenas `HTTPError: HTTP Error 503: Service Unavailable`. A instrumentação nova classifica mensagens estáticas conhecidas de admissão, fila, geração, armazenamento ou manutenção sem registrar conteúdo arbitrário. Não repetir toda a bateria apenas para recuperar informação que já foi perdida; usar nas próximas rodadas físicas/carga.

Cache R2: 34/34 verificações reais com relógio virtual em bucket exclusivo (24h, 48h, 15min, limpeza, cotas e pedidos). Playwright R2 4/4 nas últimas rodadas; teste sintético de navegador não certifica Safari/iOS físico, nem carga comercial ou conexão móvel real.

Mercado Pago: token consultado com sucesso, webhook externo rejeitou POST sem assinatura (401), site protegido (302), simulador aprovou. Primeira tentativa falhou com 402/processing_error; após cadastro de chave Pix aleatória, operador concluiu compra real de R$2,50. MP4 sintético baixado de 30s, H.264, 30fps, 320x180, marca-d'água, decodificação sem falha. Operador realizou estorno; consulta SQLite somente leitura confirmou `refund_state=confirmed` com pedido `failed`. A API retornou `pix_accept_new=false`. O registro auxiliar `approved` permanece histórico; não foi realizado novo teste HTTP de download após o estorno. Testes simulados do pacote de produção: 479 Python, 128 JS; build Vite aprovado no Dell. Estes números referem-se à rodada anterior ao diagnóstico final, não à execução futura.

Regressão final no Dell: 481 testes Python aprovados, um aviso de depreciação; última regressão JS: 128 aprovados (609 no total), build Vite aprovado. Permanecem pendentes verificação HTTP de download após estorno, operação física/comercial e revisão das configurações efetivas do perfil final. Um pico isolado de 100°C interrompeu rodada antiga; rodadas posteriores não repetiram o pico. O patch de proteção térmica adaptativa não foi presumido instalado; manter proteção do benchmark sem inventar mudança em produção.
