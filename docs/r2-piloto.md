# R2 privado e exportação antecipada — piloto

O pacote é compatível com a operação local existente. `ARENA_R2_ENABLED=0` e `ARENA_SPECULATIVE_EXPORT=0` são os padrões. Não habilita pagamentos reais. Não envie vídeos reais a um bucket antes de validar privacidade, CORS, acesso e custos.

## Política

- Originais: HD local, 7 dias. Catálogo público: janela móvel de 48h. Horários da arena permanecem os configurados anteriormente (17–00 em dias úteis, 15–00 nos finais de semana).
- Somente MP4 de prévias geradas pelo caminho protegido com marca-d'água, nunca originais. Segmentos quentes expiram pelo timestamp de início +24h; a geração antecipada existente prepara os blocos recentes. Entre 24h e 48h, o primeiro acesso faz upload sob demanda (regera localmente se necessário) e mantém o objeto por até 15 minutos, sem renovar a validade a cada hit. A janela de geração antecipada continua de 10 minutos, portanto uma interrupção longa não faz backfill automático de todas as últimas 24h. A demanda preenche as lacunas.
- Limites por prefixo dedicado: 9.000.000.000 bytes de prévias, 1.000.000.000 bytes de pedidos, incluindo pendentes. O servidor não promete franquia gratuita: outras operações, armazenamento fora do prefixo, multipart incompletos e picos podem gerar custo. Não reutilize o bucket para outros sistemas. Uma única instância de escrita. Inventário remoto a cada cinco minutos, revalidação após erro ambíguo, limpeza a cada 30s quando a API está ativa. Durante indisponibilidade, exclusão física pode atrasar; a emissão de URLs respeita o prazo. Não configurar lifecycle como único mecanismo de expiração. Configure regra de segurança de 2 dias para `rejogada-v1/` e aborto de multipart incompleto (a limpeza normal continua via API). Objetos legados só são excluídos sob o prefixo/formato reconhecido.
- URLs S3 GET assinadas por até 600s, nunca além da janela de acesso e do prazo do objeto. O endpoint local autentica os tickets e o estado do pedido antes de redirecionar. Bucket privado, sem r2.dev e sem domínio público. URLs são segredos temporários; não compartilhe logs que as contenham. Não há revogação instantânea de um link já emitido; o TTL curto reduz a exposição. Prévias são públicas apenas dentro da política existente, não são arquivos comprados.
- Duas vias independentes de upload (uma para prévias e outra para pedidos), limite nominal total de 8 Mbps, dividido em 3 Mbps para prévias e 5 Mbps para pedidos (ajuste somente depois de medir WAN), SDK com timeout e retentativa limitada. A gravação local não espera a nuvem. Fallback via endpoints locais com limitação de banda já existente; o editor tenta a URL local após falha da transferência, downloads oferecem opção local. A entrega de um pedido pago pode ocorrer localmente se R2 não responder ou o limite for atingido. O upload faltante é tentado pelo mantenedor, um pedido por ciclo. Um arquivo grande pode não caber na cota de pedidos. O índice remoto é reconstruído após reiniciar; se não for possível inventariar, novas escritas ficam bloqueadas.
- Preexportação opcional apenas após confirmação do checkout simulado ou criação confirmada do QR Pix no sandbox existente. Até 120 segundos, entrega combinada; hora completa e demais casos aguardam pagamento. Uma tentativa por pedido, até 8 admissões globais numa janela de 15 minutos; não há conta/sessão autenticada, por isso não presumimos proteção por usuário. A fila de codificação tem preferência para pedidos pagos antes de começar trabalho opcional, sem preempção de FFmpeg em andamento. O perfil de duas lanes e 32 antecipações depende da ativação explícita após o benchmark. Trabalho opcional tem baixa prioridade e não reserva a GPU caso esteja ocupada. Se pagamento chegar durante a exportação, o worker conclui e reaproveita o resultado. O prazo de 15 minutos é apenas da preparação especulativa: não cancela cobrança ou hold do provedor. Se o pagamento chegar posteriormente, o fluxo pago exporta normalmente. Nenhum link de download antes do estado `ready`. As duas horas começam após a disponibilização local do pedido pago, nunca durante o pagamento ou após aguardar o upload. Pedidos abandonados têm os arquivos locais e remotos removidos; limpeza depende do servidor ativo e de disponibilidade R2. O sandbox atual só aceita cobrança de R$50, portanto não é uma prova de Pix comercial para jogadas curtas.

## Configuração futura (não executar junto com a instalação inicial)

1. No Cloudflare, crie bucket exclusivo **Standard e privado** e token S3 Object Read & Write limitado a esse bucket. Não habilite r2.dev nem custom domain público. Guarde Access Key e Secret Key somente no Dell. Nunca envie credenciais no chat/Git. O S3 endpoint é o da conta, não o domínio do site.
2. Em Settings > CORS Policy do bucket, configure:

```json
[{"AllowedOrigins":["https://rejogada.com.br"],"AllowedMethods":["GET","HEAD"],"AllowedHeaders":["Range","If-Range"],"ExposeHeaders":["ETag","Content-Range","Content-Length","Accept-Ranges","Content-Type"],"MaxAgeSeconds":600}]
```

3. Instale SDK opcional no venv (somente nesta etapa): `uv pip install --python .venv/bin/python 'boto3>=1.36,<2'`. A integração usa o SDK oficial. Não foi necessário modificar as dependências obrigatórias.
4. Crie `/etc/arena-replay/r2.env` com `sudo install -m 0600 -o root -g root /dev/null /etc/arena-replay/r2.env` **somente se ainda não existir**. Edite com `sudoedit`. Conteúdo (substitua placeholders localmente):

```sh
ARENA_R2_ENABLED=1
ARENA_R2_ACCOUNT=ACCOUNT_ID_HEXADECIMAL_32
ARENA_R2_BUCKET=BUCKET_PRIVADO
ARENA_R2_ACCESS_KEY=ACCESS_KEY
ARENA_R2_SECRET_KEY=SECRET_KEY
ARENA_R2_PREVIEW_BYTES=9000000000
ARENA_R2_ORDER_BYTES=1000000000
ARENA_R2_UPLOAD_MBPS=8
ARENA_SPECULATIVE_EXPORT=1
```

5. Antes de ativar no site, rode o probe sintético com credenciais carregadas exclusivamente no subprocesso: `sudo bash -c 'set -a; source /etc/arena-replay/r2.env; set +a; cd /home/arena/Documents/arena-replay; exec .venv/bin/python -m backend.r2_probe --confirm-private-bucket'`. Este comando cria um objeto minúsculo, verifica acesso anônimo negado, GET assinado, Range e CORS, e tenta removê-lo. Não prova ausência de domínio público; confirme manualmente a configuração Cloudflare. Não imprime URL assinada. Não execute se bucket público. Não execute scripts de origem desconhecida com sudo.
6. Só depois de homologar: `sudo systemctl edit arena-api` e inclua `[Service]` seguido por `EnvironmentFile=/etc/arena-replay/r2.env`. Manter o arquivo de perfil otimizado anterior separado. `sudo systemctl daemon-reload`; restart do API somente quando não houver pedidos/gravações de clientes em processamento. Para reverter, use `ARENA_R2_ENABLED=0` e `ARENA_SPECULATIVE_EXPORT=0`, reinicie e preserve a limpeza do bucket via operador/lifecycle. Não exclua o bucket com vídeos comprados ainda disponíveis. A política local de retenção e as proteções da gravação permanecem inalteradas.

Referências: https://developers.cloudflare.com/r2/api/s3/presigned-urls/ ; https://developers.cloudflare.com/r2/buckets/cors/ ; https://developers.cloudflare.com/r2/examples/aws/boto3/ ; https://developers.cloudflare.com/r2/pricing/ .

## Homologação antes de qualquer ativação

`python -m pytest -q` inclui S3 simulado sem rede/credenciais e testes de acesso negado antes do pagamento, reutilização, quotas e expiração. `npm test && npm run build` no frontend. Rode o Playwright com `--optimized --encoder vaapi --speculative`, mantendo o R2 desligado. O teste verifica arquivo já preparado antes de simular Pix, acesso negado e ausência de nova codificação após aprovação. Não prova CORS ou transferência real.

Benchmark: `bash infrastructure/scripts/benchmark-payment.sh --allow-interrupt 8 2` (15 minutos, 8 clientes de prévia, 2 compras concorrentes, 20s de espera Pix simulada). Use 4/8/16 clientes e 1/2/4 compras para outras combinações. O perfil otimizado de benchmark usa duas lanes de codificação e duas vias independentes de upload. Mede `payment_to_ready_s` separadamente do tempo total; inclui intervalo de polling de 3s. Não execute enquanto câmeras reais estiverem gravando. O teste isola credenciais R2 e Mercado Pago. Não mede WAN, R2 real, qualidade real do substream nem estabilidade de 72h.
