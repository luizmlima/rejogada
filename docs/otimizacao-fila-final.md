# Fila de exportação e distribuição (homologação final)

## Decisões

- Um único proprietário de fulfillment continua responsável por cada raiz de armazenamento. O perfil novo habilita dois trabalhadores de exportação, não dois processos de API. O semáforo de vídeo permanece compartilhado (duas codificações no perfil VAAPI).
- Pedidos pagos têm prioridade na seleção de novas tarefas. Uma codificação já em execução não é interrompida. Se o Pix chegar durante uma preparação, o identificador ativo fica excluído das novas reservas até o trabalho terminar, evitando duplicidade.
- A disponibilidade local começa quando todos os arquivos de um pedido pago estão completos. O prazo de download de duas horas não depende da disponibilidade do R2. O upload não retarda a fila de codificação.
- A fila de upload consulta os estados persistidos em SQLite e os arquivos completos, portanto pode ser reconstruída após reinício. Pedidos pagos prontos têm prioridade sobre preparações não pagas; uma transferência iniciada termina normalmente. Uma falha de upload não consome tentativas de codificação nem gera estorno de um vídeo entregue localmente. Novas tentativas são espaçadas em 15 segundos.
- O R2 permanece privado. Não se emitem links de download de pedidos pendentes. As expirações e a limpeza de objetos continuam sob as regras existentes.
- O orçamento experimental é de até 32 antecipações e 960 segundos de vídeo a cada 15 minutos, combinados de até 120 segundos por pedido; apenas recortes (não hora completa). Sem vaga de codificação, a preparação opcional retorna à fila enquanto ainda for elegível.
- A banda nominal do R2 não muda: o perfil equilibrado tem duas vias independentes, com limites de payload de 3 Mbps para prévias e 5 Mbps para pedidos, somando 8 Mbps. Cada via serializa os seus uploads, sem monopolizar a outra. A preparação antecipada das prévias usa uma fila limitada e deduplicada; pedidos pagos continuam prioritários dentro da via de pedidos. Não há garantia de upload antecipado completo em 20 segundos: 23 MB exigem pelo menos 23 segundos a 8 Mbps, sem overhead; quatro arquivos desse tamanho exigem pelo menos 92 segundos em conjunto. O fallback local continua disponível.

## Homologação e ativação

Executar somente `benchmark-r2-completo.sh --allow-interrupt --balanced-upload` como supervisor systemd, com `r2-test.env` e sem câmeras reais gravando. O modo usa o bucket exclusivo de homologação, roda regressões, Playwright e a carga de 16 clientes com quatro compras concorrentes durante 15 minutos. Não repete as cargas menores nem o teste de cache já aprovados.

O relatório `/tmp/rejogada-benchmark-r2-equilibrado.tar.gz` contém `fulfillment_stages`, com tentativas de renderização e de upload, tempo desde a criação do pedido até a reserva (não equivale ao tempo desde a confirmação do pagamento), duração de renderização/finalização, tempo de fila após disponibilidade local, espera pelo lock do R2 e tempo de I/O incluindo inventário. Compare também `payment_to_ready_s`, transportes local/R2, erros, temperatura e gravação das quatro quadras. Os identificadores nos relatórios de benchmark são sintéticos.

A configuração do serviço real permanece com uma lane e orçamento padrão de oito antecipações, até a instalação explícita de `infrastructure/systemd/arena-api.service.d/45-export-queue.conf.example` como drop-in `45-export-queue.conf`. Depois de aceitar o benchmark, revisar as variáveis dos EnvironmentFiles (que podem sobrepor Environment=), recarregar o systemd e reiniciar o serviço sem pedidos ativos. Os processos de captura não precisam de alterações. O rollback de paralelismo remove esse drop-in, recarrega o systemd e reinicia a API; não há migração de schema nova para reverter.

O desempenho de VAAPI, a banda real da arena e a estabilidade prolongada com câmeras físicas ainda precisam ser validados. Não alterar a resolução/qualidade dos vídeos comprados para melhorar métricas sem homologação.

## Revisão de distribuição equilibrada

- O relatório anterior de 16 clientes revelou 3 HTTP 503 de prévias, 159/327 prévias e 0/28 primeiras transferências de compras via R2, embora 21 pedidos tenham sido enviados. O tempo de disponibilidade local após o Pix foi de 3,35s em média.
- A nova fila de prévias tem no máximo 64 itens pendentes e um ativo, com preferência por demanda e deduplicação. Geração antecipada não espera a rede; se a via está ocupada, o cliente pode recorrer ao arquivo local e o envio pendente é tentado em segundo plano. O cache continua respeitando 24h, 48h e 15min. Não há fila ilimitada nem upload de originais.
- O inventário compartilhado contabiliza reservas em voo, impede ultrapassar as cotas por grupo e preserva as validações de acesso. A recusa conhecida por falta de espaço não é tratada como erro de rede. O uploader revisita a elegibilidade sem insistir em PUTs impossíveis.
- O benchmark de 16/4 usa 500 MB para prévias e 1 GB para pedidos, no bucket exclusivo de homologação; o teto experimental é 1,5 GB, não uma reserva separada da franquia da conta. Os parâmetros de clientes, tempo do Pix e qualidade de vídeo não mudam.
- Compare separadamente a disponibilidade local após o Pix, a primeira transferência pelo R2/local, o total de pedidos com upload bem-sucedido e a latência das prévias. Não atrasar artificialmente o download para aumentar a porcentagem de R2. O benchmark continua exigindo que ambos os grupos tenham exercitado entrega pela nuvem.
- A divisão de banda é fixa nesta revisão; capacidade ociosa de uma via não é automaticamente emprestada à outra. O limite de 8 Mbps se aplica ao payload de uploads R2, não à soma da rede com os fallbacks locais ou overhead de protocolo. Quatro arquivos de 23 MB precisam de pelo menos 92s a 8 Mbps, ou aproximadamente 147s na via de pedidos de 5 Mbps, antes de overhead; não é possível garantir 90% de primeiras entregas pela nuvem em um Pix de 20s. Não alterar bitrate/qualidade ou aumentar a banda antes de medir a WAN real.
