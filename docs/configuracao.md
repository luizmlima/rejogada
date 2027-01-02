# Configuração homologada

O perfil fica em um só arquivo, versionado e sem segredos: [`infrastructure/systemd/homologada.env`](../infrastructure/systemd/homologada.env). A unidade `arena-api` lê esse arquivo direto do repositório, **depois** de `/etc/arena-replay/pilot.env`. Assim, atualizar ou reverter o código atualiza ou reverte também o perfil.

**Atenção à ordem:** um drop-in em `/etc/systemd/system/arena-api.service.d/` é lido **depois** do perfil e prevalece. É assim que entram as credenciais e um ajuste de propósito. Os drop-ins antigos `40-video-optimization.conf` e `45-export-queue.conf` tinham valores de vídeo e por isso são retirados na atualização. Uma linha `Environment=` nunca prevalece sobre um arquivo.

| Arquivo | O que guarda | No Git |
|---|---|---|
| `infrastructure/systemd/homologada.env` | vídeo, prévias, filas e banda | sim |
| `/etc/arena-replay/pilot.env` | o que é desta instalação: modo de teste, reserva de disco, identificador do HD | só o exemplo |
| `/etc/arena-replay/r2.env`, `mercadopago.env`, `email.env` | credenciais (0600, root) | nunca |

Para conferir o que está valendo no processo em execução, sem ler nenhuma credencial:

```bash
cd /home/arena/Documents/arena-replay && .venv/bin/python infrastructure/scripts/verificar-configuracao.py
```

## Atendimento e ajuda

Em `/etc/arena-replay/pilot.env`. Sem endereço, a linha correspondente não aparece no site. Só são aceitos endereços `https` de `instagram.com`; um valor inválido é registrado e ignorado.

| Variável | O que mostra |
|---|---|
| `ARENA_INSTAGRAM_URL` | "Precisa de ajuda? Fale conosco pelo Instagram." no rodapé, em Meus vídeos e no pedido |
| `ARENA_TUTORIAL_VIDEO_URL` | "Assistir ao tutorial em vídeo", em Como funciona? |
| `ARENA_EMAIL_PROVIDER` | recuperação por e-mail: [como ativar](recuperacao-por-email.md#ativar-depende-de-aprovação-do-responsável) |

## Banda de envio

**Os 50 Mbps de envio são hipótese.** Meça o link no servidor, por cabo, três vezes em horário de movimento, e use o menor valor.

| Destino | Link de 30 | **Link de 50** | Link de 100 |
|---|---:|---:|---:|
| Vídeos pelo servidor (`ARENA_MEDIA_TOTAL_MBPS`) | 14 | **28** | 64 |
| Envio ao R2 (`ARENA_R2_UPLOAD_MBPS`), 3 para prévias e 5 para compras | 8 | **8** | 8 |
| Livre, nunca emprestado: página, Pix, painel, túnel | 8 | **14** | 28 |
| Por transferência: prévia / compra | 3 / 7 | **3 / 10** | 3 / 10 |

O que o R2 não está usando é emprestado aos vídeos e devolvido no próximo pedaço quando um envio começa. No link de 50, os vídeos vão de 28 a 36 Mbps. Vídeo baixado direto do R2 não usa o link da arena.

Para outro valor, crie um drop-in em vez de editar o arquivo versionado:

```bash
printf 'ARENA_MEDIA_TOTAL_MBPS=14\nARENA_MEDIA_DOWNLOAD_STREAM_MBPS=7\n' | sudo tee /etc/arena-replay/local.env
```

```bash
sudo mkdir -p /etc/systemd/system/arena-api.service.d && printf '[Service]\nEnvironmentFile=/etc/arena-replay/local.env\n' | sudo tee /etc/systemd/system/arena-api.service.d/60-local.conf && sudo systemctl daemon-reload
```

Depois, reinicie a API fora do horário de jogos. O verificador passa a marcar esses valores como DIFERENTE, o que nesse caso é esperado.

## Retenção

| O quê | Por quanto tempo | Onde |
|---|---|---|
| Gravações originais | 7 dias | disco local, nunca no R2 |
| Catálogo público | 48 h, mais 15 min para quem já editava | — |
| Prévias e miniaturas | 48 h, até 18 GiB | disco local |
| Prévias quentes | 24 h; depois, 15 min a cada acesso | R2 |
| Vídeos comprados | 2 h depois de prontos | disco local e R2 |

Esses prazos são regras do produto, não opções.

## Horário de gravação

Segunda a sexta, 17h–00h; sábado e domingo, 15h–00h, em `America/Fortaleza`. Fica no painel (Configurações), não em variável; o verificador mostra o que está valendo.

## O que ainda se pode mudar

| Variável | Para quê |
|---|---|
| `ARENA_VAAPI_QP` | [nitidez e tamanho](#qualidade-do-vídeo-comprado) da compra em alta qualidade |
| `ARENA_PREVIEW_BITRATE_KBPS` | taxa da prévia, de 250 a 1000; 400 é [candidata](r2-consumo-e-limites.md#recomendação), a aprovar com câmera real |
| `ARENA_R2_PREVIEW_BYTES`, `ARENA_R2_ORDER_BYTES` | tetos do R2, em `r2.env`; [recomendados](r2-consumo-e-limites.md#recomendação) 8 GB e 1 GB |
| `ARENA_PREVIEW_LANES=1` | desligar a segunda prévia simultânea |
| `ARENA_PREVIEW_WARM=0` | desligar todo o preparo antecipado |
| `ARENA_VIDEO_ENCODER=cpu` ou `vaapi-strict` | diagnóstico da GPU; `strict` falha em vez de refazer na CPU |
| `ARENA_PREVIEW_DIAGNOSTICS=1` | registro detalhado das prévias no journal |
| `ARENA_PREVIEW_CACHE_MAX_MIB` | disco menor ou mais quadras |
| `ARENA_EXPORT_WORKERS`, `ARENA_VIDEO_CONCURRENCY`, `ARENA_CPU_VIDEO_*` | outro processador; medir antes |

Nomes de versões anteriores (`ARENA_PREVIEW_PAIR`, `ARENA_PREVIEW_BACKLOG`, `ARENA_MEDIA_PREVIEW_MBPS` e outros) não têm mais efeito: o que eles ligavam virou o único comportamento. O verificador lista os que sobraram em `/etc`.

## Qualidade do vídeo comprado

`ARENA_VAAPI_QP` vale **28**, decisão do responsável em 02/01/2027 (antes, 24). De 0 a 51: maior comprime mais; cada 2 pontos mudam o tamanho em cerca de 20% a 40%. Resolução, 30 FPS e H.264 não mudam. Se a GPU falhar, a CPU usa o equivalente (QP menos 2), então um só número ajusta os dois. Prévias e "redes sociais" têm taxa própria e não são afetadas. Valor fora da faixa faz a exportação falhar; o verificador avisa. Medidas: [comparação](benchmarks/qualidade-2027-01-02/README.md).

Para experimentar outro valor, com a arena fechada, acrescente-o a `local.env` e ligue o arquivo como em [Banda de envio](#banda-de-envio), se ainda não estiver ligado:

```bash
sudo touch /etc/arena-replay/local.env && sudo sed -i '/^ARENA_VAAPI_QP=/d' /etc/arena-replay/local.env && echo 'ARENA_VAAPI_QP=26' | sudo tee -a /etc/arena-replay/local.env
```

Depois reinicie a API e confira: o verificador mostra o QP em uso e o marca como DIFERENTE do perfil. Vídeos já prontos não são refeitos.

## Substream: desligado até a homologação com câmeras

`ARENA_SUBSTREAM_RTSP_BASE`, no gravador, grava também o fluxo secundário. `ARENA_USE_SUBSTREAM=1` e `ARENA_PREVIEW_SUBSTREAM_OFFSETS`, na API, usam-no nas prévias, e com ele o preparo em pares fica desligado. A compra sempre usa o fluxo principal.

Antes de ligar: filmar um cronômetro com milissegundos nos dois fluxos, no início, no meio e no fim, e repetir após desligar a câmera e após queda de rede. Aceitar somente se a diferença ficar dentro de um quadro (33 ms) em todas as medições; uma diferença que varia reprova, porque o ajuste é fixo por quadra.
