# Homologação no servidor físico

Roteiro para a versão da branch `claude/determined-bohr-l7ivx1`. Referências: `12f6a5e` (versão homologada em 29/12), `61915a3` (encerramento do desenvolvimento) e `cf07a7f` (benchmark rápido já executado no servidor, em [benchmarks/fisico-2026-12-31](../benchmarks/fisico-2026-12-31/README.md)). A etapa A foi aprovada no servidor em 31/12/2026, conforme o operador; as pendências de B e C foram reunidas na [bateria condensada](#30-bateria-condensada).

Tudo roda em um clone separado, com dados sintéticos próprios. Não lê credenciais, banco nem gravações da instalação em `/home/arena/Documents/arena-replay`. Use a conta normal, não root.

## Quando executar

| Etapa | Duração estimada, não medida | Para os serviços? |
|---|---|---|
| Testes automatizados | minutos | não, mas disputa processamento: fora do horário de jogos |
| Etapa A: alças, compra, aceleração e câmeras | 25 min | sim |
| Bateria condensada (substitui B e C) | 60 a 75 min; até 2 h com repetições | sim |
| Etapa B: 4 pessoas, cache frio | 1 h 15 | sim |
| Etapa C: 4, 8 e 16 pessoas | 2 h 30 | sim |
| Benchmark rápido (já executado) | 45 min, medido | sim |
| Cache frio, 4, 8 e 16 pessoas (contido na etapa C) | 2 h | sim |
| Benchmark completo | 6 a 8 h | sim; comece entre 00:15 e 05:30 |

Faça sem pedidos em aberto: com a API parada, nenhum pagamento é confirmado nem entregue até ela voltar.

O script só para serviços entre 00:15 e 13:30 (horário da arena). **Às 14:00 ele encerra o teste, mesmo incompleto, e religa tudo**, uma hora antes da abertura mais cedo (15:00 no fim de semana). A manutenção diária das 04:00 fica para depois da volta e ainda cabe na janela dela, até 14:45 no fim de semana e 16:45 nos dias úteis. Para outro prazo, use `--devolver-ate HH:MM`: até 14:30 no fim de semana e 16:30 nos dias úteis. Se a agenda da arena mudar, ajuste esse valor.

## 1. Instalação isolada

Primeira vez:

```bash
git clone --branch claude/determined-bohr-l7ivx1 https://github.com/luizmlima/rejogada.git ~/rejogada-comparativo
```

Se o clone já existir:

```bash
cd ~/rejogada-comparativo && git pull --ff-only
```

Dependências, somente dentro do clone:

```bash
cd ~/rejogada-comparativo && uv sync --frozen && uv pip install --python .venv/bin/python playwright==1.57.0 && .venv/bin/python -m playwright install chromium
```

```bash
cd ~/rejogada-comparativo/frontend && npm ci && npm run build
```

Confira o commit e o espaço livre (o comparativo exige 15 GB):

```bash
cd ~/rejogada-comparativo && git log -1 --oneline && git status --short && df -h .
```

## 2. Testes automatizados

```bash
cd ~/rejogada-comparativo && .venv/bin/python -m pytest -q
```

```bash
cd ~/rejogada-comparativo/frontend && npm test
```

Navegador. Cada execução cria uma pasta nova e termina com erro se algo falhar:

```bash
cd ~/rejogada-comparativo && R=~/rejogada-relatorios/$(date +%Y%m%d-%H%M%S) && mkdir -p "$R" && P=infrastructure/playwright && for t in "homologar --optimized --encoder vaapi --speculative" interface checkout_pix painel alcas antigas "multiplas --device mobile" "multiplas --device desktop"; do id=${t// --/_}; id=${id// /_}; .venv/bin/python $P/${t%% *}.py $([[ $t == *' '* ]] && echo "${t#* }") --report "$R/$id" >"$R/$id.log" 2>&1 && echo "OK $t" || echo "FALHOU $t"; done; echo "Relatórios: $R"
```

## 3. Etapas dirigidas

O `systemd-inhibit` foi recusado pela sessão SSH e não é necessário. Mantenha a sessão aberta: se ela cair, o teste é encerrado e os serviços voltam.

Somente as alças, sem parar serviços (cerca de 2 minutos):

```bash
cd ~/rejogada-comparativo && .venv/bin/python infrastructure/playwright/alcas.py --only celular pausa --report ~/rejogada-relatorios/alcas-$(date +%H%M%S)
```

Configuração em execução, comparada à do benchmark. Rode com os serviços **ativos**, antes das etapas. Só lê; mostra uma lista fixa de variáveis e nunca credenciais:

```bash
cd ~/rejogada-comparativo && .venv/bin/python infrastructure/scripts/verificar-configuracao.py
```

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --etapa a --allow-interrupt
```

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --etapa b --allow-interrupt
```

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --etapa c --allow-interrupt
```

A etapa B compara `12f6a5e`, `cf07a7f` e a versão atual, nos cenários original e equivalente. `61915a3` só precisa entrar se aparecer uma diferença que essas três não expliquem.

## 3.0 Bateria condensada

Uma rodada de cada cenário: 4 pessoas com cache frio (`12f6a5e`, `cf07a7f`, `1abb05f`), o mesmo no cenário equivalente (`12f6a5e`, `1abb05f`), 8 e 16 com cache frio e 16 com cache quente (`12f6a5e`, `1abb05f`), sempre com quatro câmeras e exportações simultâneas. Depois repete só as cargas fora das metas, inconclusivas ou com mais falhas que a referência, se couber no prazo. O tráfego a mais do cenário original já está explicado e não provoca repetição; continua no relatório como fora da meta.

Dentro da janela habitual:

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --condensado --allow-interrupt
```

Fora dela, somente na data informada e com prazo escolhido pelo operador (horário de Fortaleza):

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --condensado --allow-interrupt --manutencao-excepcional AAAA-MM-DD --devolver-ate HH:MM
```

- Em outra data a opção é recusada; nenhum horário da arena é alterado.
- Nada é parado se houver câmera gravando, horário de gravação, pedido a pagar, na fila, em processamento ou com download no prazo de 2 horas. A consulta ao banco é somente leitura e mostra apenas quantidades.
- O prazo vai até 15 minutos antes da abertura configurada. `--arena-fechada` permite passar dela, e então **nada é gravado até os serviços voltarem**.
- A senha do sudo é pedida uma vez, no início. O vigia que religa os serviços já nasce como root.
- O relatório é `relatorio-final.md`, dentro do pacote; também é gerado se o teste for interrompido.

Fica pendente: repetibilidade do que passou com uma só rodada, cenário equivalente com 8 e 16 pessoas, sessão longa, celular lento, 16 pessoas no mesmo Wi-Fi e gravações antigas com 16 pessoas.

## 3.1 Benchmark rápido

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --rapido --allow-interrupt
```

## 3.2 Testes curtos por grupo de otimização

Medem o efeito de cada grupo no mesmo código: só as opções mudam. O que cada opção faz está em [otimizacoes-experimentais.md](otimizacoes-experimentais.md). Param e religam os serviços com o mesmo vigia e as mesmas regras de horário.

### Atualizar o clone

A última execução deixou o clone em *detached HEAD* no `43c80ae`, e por isso `git pull` não funciona. Primeiro, confira que não há alterações locais. A saída deve ser vazia:

```bash
cd ~/rejogada-comparativo && git status --short
```

Volte para a branch e avance até o commit mais novo. Nada é descartado; se não for possível avançar em linha reta, o comando para e avisa:

```bash
cd ~/rejogada-comparativo && git fetch origin claude/determined-bohr-l7ivx1:refs/remotes/origin/claude/determined-bohr-l7ivx1 && git switch claude/determined-bohr-l7ivx1 && git merge --ff-only origin/claude/determined-bohr-l7ivx1 && git log -1 --oneline
```

### Navegadores no notebook

O servidor fica só com o Rejogada, as câmeras sintéticas e o controle do teste. O notebook precisa de Node.js 18 ou mais novo, cerca de 8 GB de memória, estar na tomada e na mesma rede da arena, de preferência por cabo, sem suspender. Os comandos servem para Windows, macOS e Linux.

No notebook, uma vez:

```bash
npx -y playwright@1.57.0 install chromium
```

No notebook, primeiro terminal, aberto durante todo o teste:

```bash
npx -y playwright@1.57.0 run-server --host 127.0.0.1 --port 3333
```

No notebook, segundo terminal, também aberto:

```bash
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -R 127.0.0.1:3333:127.0.0.1:3333 arena
```

A versão precisa ser a mesma do clone no servidor. Confira nele:

```bash
cd ~/rejogada-comparativo && uv pip show --python .venv/bin/python playwright | grep Version
```

Se não for 1.57.0, use no notebook a versão mostrada. O navegador só fica acessível pelo túnel. Se o notebook cair, a etapa em andamento falha, e os serviços voltam normalmente.

### Sequência completa

Estimativa de 90 minutos; exige 100 até o prazo. Dentro da janela habitual:

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --otimizacoes --allow-interrupt --navegador ws://127.0.0.1:3333/
```

Fora da janela, **manutenção excepcional**, só na data informada. Troque a data e o prazo:

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --otimizacoes --allow-interrupt --navegador ws://127.0.0.1:3333/ --manutencao-excepcional AAAA-MM-DD --devolver-ate HH:MM
```

Se a arena não abrir no dia e o prazo passar do horário de abertura, acrescente `--arena-fechada`. **Nada é gravado até os serviços voltarem.** As regras completas estão na [bateria condensada](#30-bateria-condensada).

### Em partes

| Etapa | Compara | Tempo estimado | Navegadores |
|---|---|---|---|
| `capacidade` | custo de um bloco, do par e de duas prévias juntas; energia | 5 min | não usa |
| `preparo` | preparo das 48 h em ociosidade, sem e com o par; um visitante e uma compra chegando no meio | 10 min | não usa |
| `comercial` | anterior, filas, concorrência e conjunto; 16 pessoas e cerca de 30 compras por hora | 30 min | sim |
| `extremo` | anterior, filas e conjunto; 16 pessoas e 4 compradores sem parar | 35 min | sim |
| `pronto` | conjunto, 16 pessoas com os blocos já preparados | 10 min | sim |

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --etapa preparo --allow-interrupt
```

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --etapa comercial --allow-interrupt --navegador ws://127.0.0.1:3333/
```

Com pouco tempo, faça `preparo` e `comercial`. `--navegador` é opcional, mas todas as colunas de uma comparação precisam usar o mesmo modo.

### O que não é repetido

- **4 e 8 pessoas, e 16 com cache quente:** já medidos na [bateria condensada](../benchmarks/fisico-condensado-2026-12-31/README.md). A versão "anterior" (`97d7723`) tem o mesmo processamento de vídeo do `1abb05f` medido lá.
- **"Anterior" com 16 pessoas e cache frio** volta a ser medida uma vez, porque os navegadores saíram do servidor e os números antigos deixam de ser comparáveis.
- **Decodificação pela GPU e substream:** fora do roteiro.

### Como ler

- `preparo/relatorio.md`: abaixo de 8 blocos por minuto, o preparo não acompanha as quatro quadras.
- `comercial/trabalho.md` e `extremo/trabalho.md`: quem terminou, recusas, prévias e compras por minuto.
- **Aceitar** uma opção se ela melhorar o próprio grupo, sem câmera parada, sem erro novo e sem atrasar a compra p95 em mais de 5%. É uma rodada só: diferença pequena é inconclusiva.

### Bateria dirigida (`--bateria`)

Um comando, uma senha de sudo no começo, cerca de 2h30. Compara a versão anterior às otimizações (`97d7723`) com a final (`0296e77` com todas as opções). Exige 120 minutos até o prazo. Use os navegadores no notebook, com o túnel descrito acima.

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --bateria --allow-interrupt --navegador ws://127.0.0.1:3333/ --manutencao-excepcional AAAA-MM-DD --arena-fechada --devolver-ate 23:45
```

`--arena-fechada` faz a verificação ignorar **somente** o horário habitual, só nesta execução. Câmera gravando, vídeo escrito há menos de 2 minutos, pedido aberto ou pago e download no prazo de 2 horas continuam impedindo o início. Nenhum horário da arena muda.

Antes de parar qualquer serviço, o script confere se o Chromium abre no notebook, se a porta do túnel não aceita conexões de fora e se o túnel passa pelo menos 45 Mbps.

**Ordem.** Primeiro, tudo uma vez; depois, as repetições que couberem. O que não couber aparece no relatório.

| Etapa | O que mede | Estimativa por passagem |
|---|---|---:|
| `16-frio` | 16 pessoas, nada preparado, 30 compras por hora; até 3 rodadas | 18 min |
| `16-preparado` | 16 pessoas, a hora inteira pronta; até 2 | 10 min |
| `preparo` | preparo das 48 h: um bloco e par; visitantes e compras no meio; uma e duas prévias simultâneas; limite de disco; envios ao R2 | 20 min |
| `16-extremo` | 16 pessoas, nada preparado, 8 compras por minuto; até 2 | 20 min |
| `capacidade` | custo por operação com VAAPI, 3 rodadas | 6 min |
| `recuperacao` | sobe para 4, 8 e 16 pessoas, esvazia e observa 2 minutos | 11 min |
| `16-parcial` | 16 pessoas, metade dos minutos pronta (cenário comercial); até 2 | 15 min |
| `banda` | teto de 28 + 8 Mbps, justiça e monopólio | 6 min |
| `8-frio` | controle; até 2 | 14 min |

`--duracao 180` deixa caber mais repetições, se o prazo permitir. Se o prazo chegar, a etapa em andamento é encerrada, os serviços voltam e o relatório sai com o que terminou.

**Comparação justa.** Mesmo roteiro, mesmos trechos e compras nos mesmos instantes nas duas versões. O cache de cada rodada é classificado pelo que aconteceu: só é "totalmente preparado" se nenhum pedido gerou bloco nem esperou outro ser gerado.

**Resultado:** `relatorio-final.md`, dentro do arquivo `.tar.gz` indicado no fim. As limitações da metodologia estão no próprio relatório.

### Energia: ler antes de mudar

Só leitura, com os serviços ativos:

```bash
cd /sys/devices/system/cpu && grep -H . intel_pstate/status intel_pstate/no_turbo cpu0/cpufreq/{scaling_driver,scaling_governor,energy_performance_preference,energy_performance_available_preferences,scaling_max_freq,cpuinfo_max_freq} /sys/firmware/acpi/platform_profile /sys/class/powercap/intel-rapl:0/constraint_*_{name,power_limit_uw} 2>/dev/null
```

Potência média em 60 segundos (repita durante a etapa `capacidade`, em outro terminal):

```bash
sudo bash -c 'f=/sys/class/powercap/intel-rapl:0/energy_uj; a=$(cat $f); sleep 60; b=$(cat $f); echo "$(( (b - a) / 60000000 )) W"'
```

- Potência perto do limite `long_term`: o aparelho está no máximo. Mudar o perfil não ajuda.
- Potência bem abaixo do limite, com frequência baixa: vale o teste a seguir.

**Teste temporário**, somente se a segunda situação aparecer e se `energy_performance_preference` existir. O próprio systemd devolve o valor original em 40 minutos, mesmo que a sessão caia; reiniciar também devolve. Primeiro, agende a volta:

```bash
V=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference) && echo "valor atual: $V" && sudo systemd-run --unit=rejogada-energia-volta --on-active=40min /bin/bash -c "echo $V | tee /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference"
```

Só depois de aparecer `Running timer as unit`, aplique:

```bash
echo balance_performance | sudo tee /sys/devices/system/cpu/cpu*/cpufreq/energy_performance_preference
```

Se o valor atual já for `balance_performance`, use `performance`. Rode a etapa `capacidade` de novo e compare prévias por minuto, watts e temperatura. Abaixo de 5% de ganho, não vale mudar. Para voltar antes do prazo:

```bash
sudo systemctl start rejogada-energia-volta.service
```

Não altere limites de potência, tensão ou relógio.

## 4. Cache frio com 4, 8 e 16 pessoas

Compara `12f6a5e`, `61915a3` e a versão atual em trechos que ninguém preparou, o cenário com mais risco:

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --cache-frio --allow-interrupt
```

## 5. Benchmark completo

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --allow-interrupt
```

Nenhum destes comandos usa o R2 real. A etapa com R2 (`--r2-test`) é opcional, gera operações na conta e exige o bucket de teste vazio.

## 6. Coleta e transferência dos relatórios

No servidor:

```bash
cd ~/rejogada-comparativo/storage/benchmarks && ls -lh comparativo-*.tar.gz && sha256sum comparativo-*.tar.gz
```

```bash
tar -czf ~/rejogada-relatorios.tar.gz -C ~ rejogada-relatorios
```

No notebook, pelo atalho SSH `arena`:

```bash
scp 'arena:rejogada-comparativo/storage/benchmarks/comparativo-*.tar.gz' arena:rejogada-relatorios.tar.gz .
```

Os arquivos `comparativo-*` têm só relatórios. O dos testes de navegador traz também capturas de tela e registros, todos com dados sintéticos.

## 7. Verificação e recuperação dos serviços

Antes de parar qualquer coisa, o script cria no systemd um vigia (`rejogada-religar-<número>`), que roda como root e independe do terminal. Ele prova que iniciou; sem isso, nada é parado. Depois religa os serviços quando o teste termina, falha, é interrompido ou chega ao prazo. Se o servidor reiniciar, quem traz os serviços é o próprio `arena-replay.target`, se estiver habilitado. A volta após Ctrl+C foi confirmada no servidor físico em 31/12/2026; o encerramento por prazo só foi simulado.

**Antes do teste**, confirme que os serviços voltam sozinhos após reinício e anote o estado:

```bash
systemctl is-enabled arena-replay.target; systemctl is-active arena-api arena-admin arena-recorder arena-maintenance
```

**Logo que o teste começar**, em outro terminal, confirme que o vigia está ativo:

```bash
systemctl list-units 'rejogada-religar-*' --no-pager
```

**Ensaio recomendado na primeira vez:** inicie o benchmark rápido, espere a primeira etapa e pressione Ctrl+C. Os serviços devem voltar em até um minuto.

**Depois do teste:**

```bash
systemctl is-active arena-api arena-admin arena-recorder arena-maintenance; curl -fsS --max-time 5 http://127.0.0.1:8000/api/health
```

```bash
journalctl -u 'rejogada-religar-*' --since today --no-pager
```

```bash
bash /home/arena/Documents/arena-replay/infrastructure/scripts/pilot-status.sh
```

No horário de jogo, confira no painel que as quatro câmeras estão gravando.

**Recuperação manual.** Encerre o teste, se ainda estiver rodando:

```bash
pkill -TERM -f benchmark-comparativo.sh
```

Religue os serviços:

```bash
sudo systemctl start arena-api arena-admin arena-recorder arena-maintenance
```

Se algum não iniciar:

```bash
sudo systemctl reset-failed arena-api arena-admin arena-recorder arena-maintenance; sudo systemctl restart arena-api arena-admin arena-recorder arena-maintenance
```

```bash
journalctl -u arena-api -u arena-admin -u arena-recorder -u arena-maintenance -n 80 --no-pager
```

Não pare a unidade `rejogada-religar-*` com o teste em andamento: ela é a garantia de volta dos serviços.

## 8. Antes de instalar esta versão na arena

- Confira `ARENA_PREVIEW_CACHE_MAX_MIB=18432` e o espaço livre: o cache local pode ocupar até 19,3 GB e a API exige outros 10 GB livres.
- Os três ajustes estão em um só commit depois de `61915a3`. Para desfazê-los, basta revertê-lo com `git revert`; não há migração de banco nem mudança de configuração.
