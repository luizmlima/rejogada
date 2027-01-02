# Homologação de navegador — Rejogada

A suíte usa Playwright Python com Chromium, executa o frontend compilado e uma
instância real da API, gravador sintético (FFmpeg), catálogo e SQLite temporário.
Não inicia o gravador das quadras, não usa a porta 8000, não abre o túnel, não
usa credenciais do Mercado Pago e não modifica o banco ou as gravações do Dell.
O processo remove configurações de produção herdadas e força pagamento simulado
explicitamente e encoder por CPU. Execute com a conta normal, sem sudo.

```bash
cd ~/Documents/arena-replay
uv pip install --python .venv/bin/python playwright==1.57.0
.venv/bin/python -m playwright install chromium
# Use um build atualizado do código (se ainda não existir, execute o build):
(cd frontend && npm ci && npm run build)
.venv/bin/python infrastructure/playwright/homologar.py \
  --report "/tmp/rejogada-playwright-$(date +%Y%m%d-%H%M%S)"
```

Se Chromium informar dependências de sistema faltantes, instale-as com
`.venv/bin/python -m playwright install-deps chromium` e repita o teste.
Também é possível utilizar um Chromium previamente instalado com `--chromium`.
O script gera um ZIP do relatório (JSON com status/erros e capturas de tela) no
caminho exibido no final. Compartilhe apenas esse ZIP: não contém a base real nem
credenciais reais. Os tokens das capturas pertencem ao banco temporário descartado.

Casos:
- Mobile (emulação Pixel 7): uma hora virtual com somente os primeiros 30 s
  carregados, preço e alças de corte, reprodução contínua no mesmo elemento e
  URL de mídia entre blocos, pausa sem novas solicitações, parada no fim do
  recorte, salto direto ao último trecho sem carregar o intervalo omitido e
  retorno ao começo sem conservar o buffer distante, limite de 90 s à frente,
  descarte de blocos antigos preservando o bloco anterior e liberação de mídia
  ao trocar de quadra.
- Desktop: seleção de 30 segundos, prevenção de sobreposição, R$ 2,50, compra
  simulada em alta qualidade, recuperação por e-mail e código e por link antigo em
  contextos novos, rejeição de código errado e download real com duração conferida por FFprobe.
- Mobile: mesmo fluxo de compra, com qualidade social.
- Administração desktop: senha fictícia, login incorreto e correto, proteção
  de endpoints, indicadores, filtro e detalhes dos pedidos fictícios, alteração
  persistente de horários e logout. Usa outro banco temporário e porta local
  efêmera; não altera os horários, a senha ou o serviço do Dell.

Cenários adicionais, com o mesmo isolamento e build prévio:
- `checkout_pix.py --report <novo>`: Pix em um toque com provedor sintético,
  cópia do código, cobrança única e resultado incerto.
- `retorno.py --report <novo>`: depois do pagamento. Página descartada ou fechada,
  conexão perdida, abas múltiplas, link em outro navegador, um só download
  automático, tempo restante e fim das duas horas.
- `recuperacao.py --device celular|computador --report <novo>`: convite e tutorial da
  primeira visita, aviso das duas horas, recuperação por e-mail (códigos errado,
  repetido e esgotado, falha no envio, compra em preparo, vencida e inexistente) e
  atendimento. As mensagens ficam em um arquivo temporário; nada é enviado.
- `interface.py --report <novo>`: alvos de toque, etapas e voltar do sistema,
  um só bloco quando a alça sai do trecho carregado, atalhos do desktop, renovação automática de links e
  alertas do painel (estado das câmeras simulado na resposta). Também confere
  que um toque reproduz vários blocos de 30 s seguidos, sem novo toque.
- `painel.py --report <novo>`: painel com vendas, câmeras, serviços e R2
  sintéticos; confere valores, separação entre Pix real e testes, filtros,
  alertas, número de consultas, celular e saída sem dados na página.
- `multiplas.py --device mobile|desktop --report <novo>`: três recortes em um
  pedido (conferir, editar, cancelar, remover e repor), preço total, entrega
  compilada, individual e ambas, duas qualidades, duração por FFprobe,
  decodificação completa por FFmpeg e conferência do trecho entregue. Os dois
  formatos juntos cobrem as seis combinações. Leva alguns minutos em CPU;
  `--delivery combined|individual|both` separa as partes.
  `--previews-only --dist <build>` compara as prévias com outra versão do site.
- `alcas.py --report <novo>`: vídeo com quadros numerados; confere, em celular e
  desktop, que o player pausado mostra o quadro exato de cada alça, sem pedido
  dentro do trecho carregado, sem pedido enquanto a alça está presa e com um
  bloco por vez ao soltá-la fora dele; play do início ao fim, travamento em busca, memória
  limitada e editor funcionando sem miniaturas.
- `antigas.py --report <novo>`: gravações de 24 a 48 h. Aviso sem requisições e
  sem confirmação, em celular e desktop; a virada das 48 h com a página aberta:
  pedido feito antes é pago e baixado, quem editava usa os 15 minutos extras
  mesmo recarregando, visitante novo é recusado; e servidor cheio (respostas
  simuladas): a página avisa, espera e abre sozinha.
  `--part aviso|virada|cheio` separa as partes.
- `duas_abas.py --report <novo>`: a mesma compra em duas abas. Centenas de disputas simultâneas
  pelo download automático, ao lado da decisão antiga, que precisa falhar para a prova valer;
  tentativa recusada e botão funcionando; compras diferentes. `--dist` testa outro build.
- `andamento.py --device celular|computador --part cresce|dedo|pausa|encerrada|virada --report <novo>`:
  hora ainda em gravação. A lista e o editor crescem sem mexer no recorte, no
  player ou na compra; nada muda sob o dedo; nenhuma consulta durante o pagamento
  ou com a página escondida, nem periódica para gravação encerrada; câmera interrompida; hora completa só no fim. Cada
  parte espera o intervalo real de consulta, cerca de um minuto e meio.

Desempenho fica em `infrastructure/benchmarks/`; ver
[docs/benchmarks](../../docs/benchmarks/README.md).

A execução retorna código 1 em caso de falha e continua os casos independentes,
sempre que o ambiente inicia. O diretório temporário da API é removido ao final.
A navegação restringe requisições à origem local; isso desabilita cache HTTP do
Chromium, portanto esta suíte não mede economia de cache nem tráfego de produção.

Limites: não testa Safari/iOS físico, compartilhamento nativo do sistema, reembolso real, Cloudflare externo, GPU Intel, câmeras, carga real ou
pagamentos/reembolsos reais. A emulação mobile não equivale a um aparelho físico.

### R2 real (opcional, somente bucket de teste)

Use um bucket Standard privado exclusivo e vazio, `rejogada-homologacao`, sem
URL pública/domínio público e com um token Object Read & Write restrito a ele.
Não use as credenciais ou o bucket ativo. CORS permite GET e HEAD a partir de
`http://127.0.0.1:8765`, com Range/If-Range e os mesmos cabeçalhos expostos do
bucket principal. Regra lifecycle de segurança: `rejogada-v1/`, 1 dia.
O runner usa essa porta local fixa e recusa bucket não vazio; não execute em
paralelo nem use esse bucket com outros serviços. O lock local evita duas
execuções no mesmo usuário/host. A limpeza tenta excluir somente o prefixo de
teste após encerrar o servidor. Se a rede cair ou o processo for morto, verifique
o bucket e a regra de expiração antes de tentar novamente.

Carregue somente credenciais do bucket de teste em variáveis de ambiente
`ARENA_R2_ACCOUNT`, `ARENA_R2_BUCKET`, `ARENA_R2_ACCESS_KEY`, `ARENA_R2_SECRET_KEY`,
e execute:

```
.venv/bin/python infrastructure/playwright/homologar.py --r2-test --optimized --encoder vaapi --speculative --report /tmp/rejogada-playwright-r2
```

Não use um arquivo de configuração de produção. O modo padrão continua isolado
sem nuvem. O modo R2 usa pagamentos fictícios, armazenamento local temporário,
100 MB de limite para prévias e 100 MB para pedidos e upload de 8 Mbps. Exige
transferência real do primeiro segmento pelo navegador, presença do arquivo no
R2 antes do pagamento, rejeição de GET anônimo e download autenticado via
navegador após a confirmação. Mede a transferência, sem registrar URLs assinadas
nos JSONs de métricas; redige queries nas mensagens de erro. Não mede acesso pelo
túnel público, concorrência, cache frio de 24–48h ou Safari físico. Confirme a
limpeza do bucket após o teste, inclusive se o processo falhar.

Antes dos cenários, o runner verifica um objeto sintético com GET completo e
Range GET assinados usando a origem exata `http://127.0.0.1:8765`. Se o CORS não
permitir essa origem ou o R2 rejeitar a assinatura, interrompe a execução com
uma mensagem específica. O relatório de rede `r2-network.jsonl` distingue
redirecionamento, fallback local, resposta R2 e erro de CORS/CSP sem salvar URLs
ou assinaturas. O bucket de produção e suas configurações não são alterados.

## Compra com Pix em um toque (provedor simulado)

`checkout_pix.py` complementa os quatro cenários, que usam pagamento simulado.
Um provedor em memória, com o formato de produção, verifica que nenhum pedido
existe antes de "Pagar com Pix", que toque duplo gera uma só cobrança, que a
exportação antecipada ocorre durante o pagamento sem liberar arquivos e que uma
resposta perdida não permite segunda cobrança. Não acessa o Mercado Pago.

    .venv/bin/python infrastructure/playwright/checkout_pix.py --report /tmp/rejogada-pix-<novo-id>
