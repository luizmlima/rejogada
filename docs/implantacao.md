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

Fora do horário de jogos, sem pedido aberto nem download no prazo de 2 horas. Site e Pix ficam fora do ar por alguns minutos. Esta versão **não muda dependências, preços nem credenciais**. Ela acrescenta duas tabelas ao banco e não altera as existentes.

**1. Confira se a arena está parada.** O clone precisa estar no commit novo. Sem impedimento, o comando mostra só o próximo horário de abertura:

```bash
cd ~/rejogada-comparativo && .venv/bin/python infrastructure/benchmarks/verificar-ocioso.py --storage /home/arena/Documents/arena-replay/storage
```

**2. Anote a versão atual e confira alterações locais.** A segunda parte não pode mostrar nada:

```bash
cd /home/arena/Documents/arena-replay && git rev-parse HEAD | tee ~/rejogada-versao-anterior.txt && git status --short
```

**3. Guarde uma cópia do banco e da configuração:**

```bash
cd /home/arena/Documents/arena-replay && .venv/bin/python -m recorder.backup --create && sudo cp -a /etc/arena-replay /etc/arena-replay.antes
```

**4. Pare os serviços:**

```bash
sudo systemctl stop arena-replay.target
```

**5. Troque o código.** Substitua `COMMIT` pelo commit aprovado:

```bash
cd /home/arena/Documents/arena-replay && git fetch origin claude/determined-bohr-l7ivx1 && git switch --detach COMMIT
```

**6. Compile a página e instale as unidades:**

```bash
cd /home/arena/Documents/arena-replay && (cd frontend && npm ci && npm run build) && bash infrastructure/scripts/install-pilot-services.sh
```

**7. Ligue e confira:**

```bash
sudo systemctl start arena-replay.target
```

```bash
cd /home/arena/Documents/arena-replay && bash infrastructure/scripts/pilot-status.sh && .venv/bin/python infrastructure/scripts/verificar-configuracao.py
```

Depois, pelo celular: abrir uma gravação, mover as alças e criar um recorte. No painel: quatro quadras e nenhum alerta novo.

As prévias são preparadas de novo uma vez, porque o formato interno mudou. Nas primeiras horas, trechos ainda não preparados demoram mais. De preferência, atualize logo depois de fechar, para o preparo ocorrer de madrugada.

Os arquivos antigos `40-video-optimization.conf`, `45-export-queue.conf` e `optimization.env`, se existirem em `/etc`, não atrapalham: o perfil novo prevalece. **Mantenha-os até não precisar mais reverter.**

## Reverter

Use se uma compra falhar, a gravação parar ou o site ficar instável. Fotografe ou copie o erro antes.

```bash
sudo systemctl stop arena-replay.target
```

```bash
cd /home/arena/Documents/arena-replay && git switch --detach "$(cat ~/rejogada-versao-anterior.txt)" && (cd frontend && npm ci && npm run build) && bash infrastructure/scripts/install-pilot-services.sh && sudo systemctl start arena-replay.target
```

**Não restaure o banco.** A versão anterior lê o banco atual e ignora as tabelas novas; restaurar a cópia apagaria os pedidos feitos desde então. Isso foi ensaiado com um banco sintético: criado na `12f6a5e`, aberto pela versão nova e de novo pela antiga. A cópia serve só para banco danificado.

O instalador precisa rodar também na reversão: a unidade nova aponta para um arquivo que a versão antiga não tem. As miniaturas guardadas em `storage/previews/api/*.webp` ficam sem uso e podem ser apagadas se a reversão for definitiva.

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

Cerca de 30 minutos. Mede só o que mudou nesta etapa e compara com a versão homologada em 31/12 (`0296e77`):

| Parte | O que precisa acontecer |
|---|---|
| `compras` | 16 pessoas e compras ao mesmo tempo: compra pronta em tempo próximo ao da versão sem segunda prévia (p95 de 8,7 s em 31/12; a homologada deu 13,2), sem piorar a abertura do vídeo |
| `banda` | total até 36 Mbps com o R2 parado e 28 com ele enviando; quem abre 7 ou 12 fluxos não deixa nenhuma das outras três pessoas abaixo de 1,5 Mbps, inclusive no mesmo Wi-Fi |
| `recuperacao` | depois da sobrecarga, filas vazias, memória estável e preparo retomado (recentes, antigos e pares) |

Prepare o clone:

```bash
cd ~/rejogada-comparativo && git status --short && git fetch origin claude/determined-bohr-l7ivx1 && git switch --detach FETCH_HEAD && git log -1 --oneline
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
