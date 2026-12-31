# Homologação no servidor físico

Roteiro para a versão da branch `claude/determined-bohr-l7ivx1`. Referências: `12f6a5e` (versão homologada em 29/12) e `61915a3` (encerramento do desenvolvimento, antes dos três ajustes finais). **Os ajustes finais só passaram por revisão estática**: este roteiro é a primeira execução deles.

Tudo roda em um clone separado, com dados sintéticos próprios. Não lê credenciais, banco nem gravações da instalação em `/home/arena/Documents/arena-replay`. Use a conta normal, não root.

## Quando executar

| Etapa | Duração estimada, não medida | Para os serviços? |
|---|---|---|
| Testes automatizados | minutos | não, mas disputa processamento: fora do horário de jogos |
| Benchmark rápido | 1 h | sim |
| Cache frio, 4, 8 e 16 pessoas | 2 h | sim |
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

## 3. Benchmark rápido

```bash
cd ~/rejogada-comparativo && bash infrastructure/scripts/benchmark-comparativo.sh --rapido --allow-interrupt
```

## 4. Cache frio com 4, 8 e 16 pessoas

Compara `12f6a5e`, `61915a3` e a versão atual em trechos que ninguém preparou, o cenário com mais risco:

```bash
cd ~/rejogada-comparativo && systemd-inhibit --what=sleep:idle bash infrastructure/scripts/benchmark-comparativo.sh --cache-frio --allow-interrupt
```

## 5. Benchmark completo

```bash
cd ~/rejogada-comparativo && systemd-inhibit --what=sleep:idle bash infrastructure/scripts/benchmark-comparativo.sh --allow-interrupt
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

No outro computador, trocando `USUARIO` e `SERVIDOR`:

```bash
scp 'USUARIO@SERVIDOR:rejogada-comparativo/storage/benchmarks/comparativo-*.tar.gz' USUARIO@SERVIDOR:rejogada-relatorios.tar.gz .
```

Os arquivos `comparativo-*` têm só relatórios. O dos testes de navegador traz também capturas de tela e registros, todos com dados sintéticos.

## 7. Verificação e recuperação dos serviços

Antes de parar qualquer coisa, o script cria no systemd um vigia (`rejogada-religar-<número>`), que roda como root e independe do terminal. Ele prova que iniciou; sem isso, nada é parado. Depois religa os serviços quando o teste termina, falha, é interrompido ou chega ao prazo. Se o servidor reiniciar, quem traz os serviços é o próprio `arena-replay.target`, se estiver habilitado. **O mecanismo foi validado só por simulação e revisão estática: na primeira vez, acompanhe.**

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
