# Instalar, atualizar, diagnosticar e reverter

Todos os comandos são para o servidor da arena, com o usuário `arena`. A instalação fica em `/home/arena/Documents/arena-replay` e as medições, em um clone separado, `~/rejogada-comparativo`.

## Primeira instalação

Requisitos: Ubuntu 24.04, `uv`, Node.js, FFmpeg com VAAPI e Docker para o MediaMTX. Detalhes de câmeras, HD externo e backup em [operacao.md](operacao.md); R2 em [r2-piloto.md](r2-piloto.md); Pix em [pix-producao.md](pix-producao.md).

```bash
cd /home/arena/Documents/arena-replay && uv sync --locked && (cd frontend && npm ci && npm run build)
```

```bash
cd /home/arena/Documents/arena-replay && sudo docker compose up -d mediamtx && bash infrastructure/scripts/install-pilot-services.sh
```

O instalador copia as unidades e, na primeira vez, o modelo de `/etc/arena-replay/pilot.env`. Não inicia nem habilita nada e não toca em credenciais.

```bash
sudo systemctl enable --now arena-replay.target
```

## Atualizar (deploy)

Fora do horário de jogos, sem pedido aberto nem download no prazo de 2 horas. O comando roda no clone separado, `~/rejogada-comparativo`, e leva a produção para o commit em que o clone está. Use `tmux`, para uma queda do SSH não atrapalhar.

**1. Coloque o clone na versão aprovada.** Substitua `COMMIT`:

```bash
cd ~/rejogada-comparativo && git fetch origin main && git switch --detach COMMIT && uv sync --frozen
```

**2. Ensaie.** Compila, testa com uma cópia do banco e confere se a arena está parada. Não altera nada:

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/atualizar.sh --conferir
```

**3. Atualize:**

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/atualizar.sh
```

Se a arena não abre hoje, acrescente `--arena-fechada` **ao ensaio e à atualização**: ignora só o horário de funcionamento e só naquela execução, sem mudar a agenda. Gravação, pagamento, exportação ou download no prazo continuam impedindo.

O que o comando faz:

| Antes de parar o site | Depois |
|---|---|
| recusa alterações locais, mudança de dependências e arena em uso | troca código, página já compilada e unidades do systemd |
| compila e monta a aplicação com o perfil homologado | retira os drop-ins `40-video-optimization` e `45-export-queue`, substituídos pelo perfil |
| abre uma **cópia** do banco com a versão nova | liga e exige resposta da API, da página e quatro serviços ativos |
| guarda versão, página e configuração | faz a cópia verificada do banco, com tudo parado; sem ela, não troca a versão |
| | mostra a configuração em uso e se novas cobranças estão liberadas |

Qualquer falha depois da parada, inclusive Ctrl+C, traz a versão anterior de volta e confere se ela responde. O site fica fora do ar cerca de um minuto; se houver um envio terminando, a API pode esperar até 15 minutos para parar.

As cópias ficam em `~/rejogada-implantacoes/` e, com acesso só de root por conter credenciais, em `/etc/arena-replay-anterior/`. Apague as antigas quando a versão nova estiver aprovada.

Depois, siga a [aprovação visual](homologacao.md#aprovação-visual-e-funcional). As prévias são preparadas de novo uma vez; nas primeiras horas, trechos ainda não preparados demoram mais. De preferência, atualize logo depois de fechar.

## Reverter

Use se uma compra falhar, a gravação parar ou o site ficar instável. Copie o erro antes.

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/atualizar.sh --reverter
```

Em emergência, com pedidos abertos, acrescente `--mesmo-em-uso`: o site para por instantes e os pedidos continuam depois.

**O banco nunca é restaurado**, porque isso apagaria pedidos e pagamentos recentes. A versão nova só acrescenta tabelas (`payment_checks`, `provider_health` e `order_contacts`); as anteriores abrem o mesmo banco e as ignoram. Compras feitas durante uma reversão não ficam associadas ao e-mail. Isso foi ensaiado com um banco sintético. A cópia serve só para banco danificado, com ajuda.

Riscos conhecidos: a versão antiga não corrige sozinha um pagamento recusado pelo provedor, e não conhece as miniaturas `.webp` em `storage/previews/api`, que ficam sem uso.

Se nem a atualização nem a reversão religarem o site:

```bash
sudo systemctl reset-failed 'arena-*'; sudo systemctl start arena-replay.target; sudo journalctl -u arena-api -n 100 --no-pager
```

## Diagnosticar

| Dúvida | Comando |
|---|---|
| Está tudo ativo? | `bash infrastructure/scripts/pilot-status.sh` |
| O perfil homologado está valendo? | `.venv/bin/python infrastructure/scripts/verificar-configuracao.py` |
| O que aconteceu hoje? | `sudo journalctl -u arena-api -u arena-recorder --since today --no-pager -n 200` |
| Banda, preparo e prévias agora | `python3 -m json.tool storage/.media-delivery.json` |
| O R2 responde e está privado? | passo 5 de [r2-piloto.md](r2-piloto.md) |
| Pagamento parado | painel, "Consultar pagamento"; estados em [pix-estados-e-erros.md](pix-estados-e-erros.md) |

Os registros não trazem e-mail, código Pix nem links, mas revise antes de enviar a alguém.

## Validação física curta

Executada em 01/01/2027 na `a1faca1` ([resultado](desempenho.md)). **Não precisa ser repetida** para a versão atual: depois dela não mudou nada na fila de vídeo, na codificação nem na banda. Use de novo só se algum desses pontos mudar. Cerca de 30 minutos.

Prepare o clone:

```bash
cd ~/rejogada-comparativo && git status --short && git fetch origin main && git switch --detach FETCH_HEAD && git log -1 --oneline
```

```bash
cd ~/rejogada-comparativo && uv sync --frozen && uv pip install --python .venv/bin/python playwright==1.57.0 && (cd frontend && npm ci && npm run build)
```

No notebook, na tomada e **sem suspender**, dois terminais abertos durante todo o teste:

```bash
npx -y playwright@1.57.0 run-server --host 127.0.0.1 --port 3333
```

```bash
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -R 127.0.0.1:3333:127.0.0.1:3333 arena
```

No servidor, entre 00:15 e 13:30, de preferência dentro de `tmux`:

```bash
cd ~/rejogada-comparativo && bash infrastructure/benchmarks/benchmark.sh rapido --allow-interrupt --navegador ws://127.0.0.1:3333/
```

O teste para os serviços e os religa sozinho ao terminar, falhar, ser interrompido ou chegar às 14:00. O resultado é o `.tar.gz` indicado no fim. Para repetir só uma parte:

```bash
cd ~/rejogada-comparativo && bash infrastructure/benchmarks/benchmark.sh cenario banda --allow-interrupt
```

Se os serviços não voltarem:

```bash
sudo systemctl reset-failed 'arena-*'; sudo systemctl start arena-replay.target
```
