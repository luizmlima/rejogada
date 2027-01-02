# Arquitetura — Rejogada

## Topologia

Uma arena, quatro câmeras IP Intelbras VIPC 1230 B G2 (a confirmar fisicamente). Main stream RTSP H.264 Full HD, 30 fps, referência 4 Mbps. Substream de resolução reduzida opcional, somente após calibração temporal. MediaMTX recebe fluxos de teste; FFmpeg grava e exporta. Dell Latitude 5420 com Ubuntu, armazenamento local/HD externo planejado. O recorder é independente do serviço web.

```text
Câmeras -> recorder -> originais locais (7 dias)
                            |
                 catálogo / preparação FFmpeg (VAAPI ou CPU)
                            |
             FastAPI + SQLite + React (loopback :8000)
                      |              |
           Cloudflare Tunnel        R2 privado
         HTML/API/Pix webhook       prévias/exports (GET assinado)
                      |              |
                     navegador mobile
Admin privado (:8001) -> mesmo armazenamento, sem publicação via túnel
```

`backend/pilot_server.py` compõe a aplicação; `backend/main.py` oferece catálogo, checkout, downloads e prévias; `backend/orders.py` guarda estados SQLite; `backend/fulfillment.py` controla exportações; `backend/speculative.py`, `backend/order_upload.py`, `backend/preview_upload.py`, `backend/r2_cache.py` gerenciam processamento antecipado e distribuição. `recorder/` contém captura, agenda, catálogo e manutenção. `video_worker/` contém a codificação. Frontend em `frontend/src/`; admin em `backend/admin_ui/`, com agregados em `backend/reports.py` e contadores diários em `backend/usage.py` (ver docs/admin-dashboard.md).

## Editor e mídia

- Editor mobile-first, hora virtual, 30 s iniciais; nunca baixar a gravação inteira para editar. A faixa de corte de duas alças é independente da barra de progresso/buffer. Reproduzir somente o intervalo selecionado, atualizar preço conforme segundos, saltar diretamente para outro segmento. MP4 fragmentado com MSE, fallback de compatibilidade; Safari físico ainda não homologado.
- Abrir uma gravação não seleciona nada: o recorte de 30 s começa em "Começar recorte" e só entra na compra em "Adicionar jogada". Sem recorte, a reprodução segue pela gravação: os próximos blocos carregam sozinhos, dentro do mesmo buffer. Com recorte, reproduz somente o recorte. O carrinho vale para a sessão da aba (`sessionStorage`); pedidos e códigos continuam no aparelho.
- Blocos reutilizáveis de até 30 s, buffer de 60–90 s à frente conforme necessidade, limitado ao recorte (arredondamento de segmentos pode trazer alguns segundos adjacentes); manter bloco anterior, descarte progressivo, pausa sem novas buscas contínuas. Evitar nova codificação por mudança de alças. O vídeo aparece enquanto o bloco ainda chega, na mesma requisição, e um salto distante não apaga o que já carregou: [player](docs/player.md).
- Alças usam o próprio player, pausado: dentro do que já carregou, só mudam o ponto mostrado (até dez vezes por segundo, uma busca por vez). Fora disso, nada é pedido enquanto a alça está presa, mesmo parada: a referência são as miniaturas. Ao soltar (ou soltar a tecla), entra um bloco de 30 s do relógio, o mesmo da navegação e da geração antecipada, com um download por vez. Não há endpoint de quadro nem FFmpeg por movimento. Com alças distantes, ficam na memória no máximo 120 s de vídeo mais os blocos das duas pontas. Regras em `frontend/src/scrub.mjs`.
- Miniaturas da régua são imagens aproximadas e opcionais: uma tira WebP de 5 a 11 KB a cada 120 s (12 cenas de 160×90, com marca), em `GET /api/courts/{quadra}/filmstrip/{segundo}`. Geradas uma vez para todos, uma por vez, com prioridade mínima de CPU e disco e sem ocupar vaga de vídeo; guardadas 48 h junto das prévias, nunca no R2. O navegador só pede as visíveis, uma por vez, depois do primeiro bloco de vídeo. Têm vagas e limite de requisições próprios, para nunca disputar com compra ou prévia. Se falharem, a régua fica sem imagem e o editor segue igual.
- A lista de horários começa em uma marca de 30 s ainda válida por pelo menos um minuto, igual para todos os visitantes; o limite de 48 h das requisições é exato. Exceção aprovada: quem já editava aquela hora tem mais 15 minutos, por passe assinado e não renovável (`backend/edit_pass.py`). Pedido criado a tempo não depende mais desse limite. Regras em docs/gravacoes-24-48h.md; limites e capacidade em docs/capacidade-e-limites.md.
- Prévias locais valem 48 h desde a geração, dentro do orçamento configurado (`ARENA_PREVIEW_CACHE_MAX_MIB`). Faltando espaço, saem primeiro as vencidas, depois as com mais de 24 h e por último as recentes. Endereços assinados continuam valendo no máximo 24 h.
- Quem sai da página, troca de quadra, horário ou ponto deixa a fila de prévias. Bloco já em codificação é concluído, por ser compartilhado, mas só vai ao R2 quando alguém presente o pedir.
- Cache R2 por idade da gravação: até 24h quente, 24–48h sob demanda por 15 min. Geração antecipada prepara os blocos recentes e, em ociosidade, as 48 h que faltarem, estas só em disco local (docs/preparo-antecipado.md). Cotas nominais 9 GB para prévias e 1 GB para pedidos; conta/buckets compartilham franquia, sem garantia de custo zero. Com a cota cheia, blocos novos deixam de ir ao R2 e saem pelo servidor; não há remoção antecipada dos antigos (docs/r2-consumo-e-limites.md).
- Duas vias de upload de payload, 3/5 Mbps (8 Mbps total configurado). Fallback local limitado por banda/admissão; não atrasar entrega só para aumentar métricas R2. O que elas não usam é emprestado à entrega local, que tem teto único (28 Mbps, até 36) e lugares divididos por visita (`backend/media_delivery.py`, docs/media-delivery.md). Ajuste de banda só após medir WAN real.
- Duas vagas de vídeo para exportações e prévias; decodificação e filtros na CPU, codificação em VAAPI, com nova tentativa na CPU. Ordem: gravação, compra, bloco pedido, busca antecipada, preparo. A segunda prévia e todo trabalho antecipado cedem a vaga quando chega uma compra (`backend/preview_turn.py`). Perfil em `infrastructure/systemd/homologada.env`, explicado em docs/configuracao.md. Um processo API por raiz de armazenamento. Nunca relaxar proteção de gravação, limites ou locks para acelerar benchmarks.

## Pagamentos

Checkout Transparente Orders, Pix exclusivamente. Preço calculado no backend; e-mail de pagador enviado por HTTPS, sem cadastro; no banco fica só um resumo com chave, usado na recuperação por e-mail (docs/recuperacao-por-email.md). Intenção persistida antes do POST, referência/idempotência estável. Resposta incerta entra em revisão, sem recriação cega. Webhook autenticado HMAC, decisão financeira sempre por consulta autenticada ao provedor, incluindo identidade, valor e status. Nunca expor QR ou link privado nos logs. Pagamentos simulados/sandbox segregados. Expiração de cobrança 30 min, preparação antecipada 15 min, limites antiabuso; hora completa aguarda aprovação. Download disponível por 2h após finalização do pedido pago. Estorno total confirmado revoga novas autorizações; URL assinada já emitida pode continuar válida até expirar, arquivo previamente baixado não pode ser recolhido. Estornos fora da janela ativa exigem conciliação administrativa (ver docs/pix-producao.md).

## Operação e fronteiras de confiança

`arena-api`, `arena-admin`, `arena-recorder`, `arena-maintenance`, `cloudflared`. API/admin loopback; origem confia em cabeçalhos Cloudflare somente quando configuração e origem dedicada permitem. Cloudflare Access no site durante piloto, exceção exata `/api/pix/webhook`; nunca tornar toda a API pública para receber webhooks. Bucket `rejogada-media` privado; `rejogada-homologacao` separado e vazio antes dos testes, tokens distintos. Credenciais root-only em `/etc/arena-replay`. Não versionar arquivos reais, senhas, banco, gravações, relatórios com segredos ou URLs assinadas. Limpeza R2 depende da API e da rede; lifecycle de segurança não é expiração exata.

## Validação e evolução

Testes Python/JS, Playwright em ambiente isolado, benchmark sintético e teste real de Pix são evidências diferentes. Quatro câmeras físicas, WAN, HD, Android/iPhone reais e estabilidade 72h ainda precisam de homologação. Não extrapolar simulações para SLA comercial. Não retirar limites para esconder recusas. Resultados e decisões em docs/desempenho.md; pendências em docs/project-status.md e docs/site-release.md. Medições em `infrastructure/benchmarks/`; roteiros antigos em `infrastructure/historico/`.
