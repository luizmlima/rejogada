#!/usr/bin/env bash
# Comparativo 12f6a5e x versão atual no servidor físico, com um só comando.
# Execute em um clone separado da instalação, com a conta normal (sem sudo).
# Leia docs/benchmarks/editor-alcas/README.md antes.
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")/../.."
usage() {
    cat >&2 <<'T'
Uso: bash infrastructure/scripts/benchmark-comparativo.sh [opções]
  --rapido            cerca de 1 hora, para conferir a instalação (padrão: de 6 a 8 horas)
  --cache-frio        só 4, 8 e 16 pessoas em trechos que ninguém preparou; compara
                      12f6a5e, 61915a3 e a versão atual (cerca de 2 horas, estimado)
  --etapa a|b|c       homologação dirigida (docs/homologacao-fisica.md); tempos estimados:
                      a: alças, compra, aceleração por operação e câmeras (25 min)
                      b: 4 pessoas, cache frio, cenários original e equivalente (1 h 15)
                      c: 4, 8 e 16 pessoas, cache frio e quente, gravações antigas (2 h 30)
                      um grupo de otimizações de cada vez, contra o commit anterior a ele:
                      capacidade: custo de cada operação, par de blocos e energia (5 min)
                      preparo: preparo das 48 h em ociosidade, sem e com o par (10 min)
                      comercial: 16 pessoas e uma compra a cada 2 minutos (30 min)
                      extremo: 16 pessoas e compras sem parar (35 min)
                      pronto: 16 pessoas com os blocos já preparados (10 min)
  --otimizacoes       as cinco etapas acima, nesta ordem (estimativa: 90 min)
  --bateria           bateria física dirigida: capacidade, preparo das 48 h, banda, 8 e 16
                      pessoas com cache frio, parcial e preparado, extremo e recuperação;
                      a versão anterior contra a final. Mede tudo uma vez e repete o mais
                      importante enquanto couber (precisa de 120 min até o prazo)
  --duracao MIN       com --bateria: nenhuma etapa começa se não couber neste tempo (padrão 150)
  --navegador ws://127.0.0.1:PORTA
                      navegadores em outra máquina, por túnel SSH (só comercial,
                      extremo, pronto, --otimizacoes e --bateria): o servidor deixa de medir o próprio teste
  --condensado        pendências de b e c em uma rodada, repetindo só o que ficar fora das
                      metas ou inconclusivo (estimativa: 60 a 75 min; no máximo 2 h)
  --manutencao-excepcional AAAA-MM-DD
                      permite rodar fora da janela habitual somente na data informada, que
                      precisa ser hoje. Exige --devolver-ate e recusa se houver gravação
                      ou pedido em andamento. Não muda nenhum horário da arena
  --arena-fechada     com a opção anterior: a arena não abre hoje, então o prazo pode
                      passar da abertura. NADA É GRAVADO enquanto o teste durar
  --allow-interrupt   para e depois religa os serviços arena-* desta máquina;
                      sem esta opção o teste recusa rodar com eles ativos
  --devolver-ate HH:MM
                      horário da arena em que os serviços voltam mesmo que o teste
                      não tenha terminado (padrão 14:00)
  --r2-test           acrescenta o R2 real, somente bucket rejogada-homologacao vazio
  --cpu               usa CPU em vez de VAAPI
T
    exit 2
}
quick=0 cold=0 condensed=0 improvements=0 battery=0 length= step= interrupt=0 r2=0 encoder=vaapi limit= exceptional= closed=0 storage= browser=
while (($#)); do
    case $1 in
        --devolver-ate) shift; limit=${1:-} ;;
        --etapa) shift; step=${1:-}; [[ $step =~ ^(a|b|c|capacidade|preparo|comercial|extremo|pronto)$ ]] || usage ;;
        --otimizacoes) improvements=1 ;;
        --bateria) battery=1 ;;
        --duracao) shift; length=${1:-}; [[ $length =~ ^[1-9][0-9]{1,2}$ ]] || usage ;;
        --navegador) shift; browser=${1:-}; [[ $browser =~ ^ws://127\.0\.0\.1:[0-9]{2,5}/?$ ]] || usage ;;
        --manutencao-excepcional) shift; exceptional=${1:-}; [[ $exceptional =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || usage ;;
        --condensado) condensed=1 ;; --arena-fechada) closed=1 ;;
        --rapido) quick=1 ;; --cache-frio) cold=1 ;; --allow-interrupt) interrupt=1 ;; --r2-test) r2=1 ;; --cpu) encoder=cpu ;; *) usage ;;
    esac
    shift || usage
done
# The exceptional deadline is always chosen by the operator, never assumed.
[[ -z $exceptional || $limit ]] || usage
[[ $exceptional ]] || ((closed == 0)) || usage
limit=${limit:-14:00}
[[ $limit =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || usage
((quick + cold + condensed + improvements + battery < 2 && cold + condensed + r2 < 2)) || usage
[[ -z $step ]] || ((quick + cold + condensed + improvements + battery + r2 == 0)) || usage
((improvements + battery + r2 < 2)) || usage
[[ -z $length ]] || ((battery)) || usage
length=${length:-150}
fail() { echo "ERRO: $*" >&2; exit 1; }
[[ -z $browser || $step =~ ^(comercial|extremo|pronto)$ ]] || ((improvements + battery)) || usage
[[ $EUID != 0 ]] || fail 'execute com a conta normal; sudo só é pedido se for preciso parar serviços.'
[[ $(uname -s) == Linux ]] || fail 'somente Linux.'
for tool in git ffmpeg ffprobe npm tar flock pgrep; do command -v "$tool" >/dev/null || fail "falta o programa $tool."; done
# Capture first: with pipefail, grep -q would close the pipe on ffmpeg.
encoders=$(ffmpeg -hide_banner -encoders 2>/dev/null)
[[ $encoders == *libwebp* ]] || fail 'este FFmpeg não tem libwebp, necessário para as miniaturas.'
[[ $encoder == cpu || -r /dev/dri/renderD128 && -w /dev/dri/renderD128 ]] || fail 'sem acesso a /dev/dri/renderD128 (grupo render); corrija ou use --cpu.'
if [[ $browser ]]; then
    port=${browser##*:} port=${port%/}
    (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null || fail "nenhum navegador responde em $browser; confira o túnel SSH."
fi
[[ ! -L storage ]] || fail 'storage não pode ser um link.'
for commit in 12f6a5e 61915a3 cf07a7f 1abb05f 97d7723 e6ea42f 0296e77; do
    git rev-parse --verify -q "$commit^{commit}" >/dev/null || fail "commit $commit ausente; use um clone completo do repositório."
done
[[ -z $(git status --porcelain) ]] || fail 'há alterações locais; use um clone limpo para o resultado ser reproduzível.'
exec 9>"/tmp/rejogada-comparativo-$UID.lock"
flock -n 9 || fail 'outro comparativo está em execução.'

# --- dependências do teste, somente dentro deste clone ---
if [[ ! -x .venv/bin/python ]]; then
    command -v uv >/dev/null || fail 'falta o uv para criar o ambiente deste clone.'
    uv sync --frozen
fi
units=()
for unit in arena-api arena-admin arena-recorder arena-maintenance; do
    if systemctl is-active --quiet "$unit" 2>/dev/null; then units+=("$unit"); fi
done
if ((${#units[@]})) && ! ((interrupt)); then
    fail "serviços ativos: ${units[*]}. Faça o teste sem partidas nem pedidos e acrescente --allow-interrupt (eles são religados ao final)."
fi

# Read-only. Prints the opening time of today; fails if anything is in progress.
idle() { .venv/bin/python infrastructure/scripts/verificar-ocioso.py --storage "$storage" $( ((closed)) && echo --arena-fechada); }
# The services must be back before the arena opens (17h on weekdays, 15h on weekends).
# The daily maintenance also needs them: it accepts to run until 15 minutes before.
deadline=0
if ((${#units[@]})); then
    read -r hour minute weekday today <<<"$(TZ=America/Fortaleza date '+%H %M %u %F')"
    now=$((10#$hour * 60 + 10#$minute)) until=$((10#${limit%:*} * 60 + 10#${limit#*:}))
    latest=$((weekday >= 6 ? 14 * 60 + 30 : 16 * 60 + 30))
    if [[ $exceptional ]]; then
        [[ $exceptional == "$today" ]] || fail "a autorização excepcional é de $exceptional e hoje é $today; nada foi parado."
        storage=$(systemctl show -p WorkingDirectory --value arena-api)/storage
        opening=$(idle) || fail 'a arena está em uso ou não foi possível conferir; nada foi parado.'
        opens=$((10#${opening%:*} * 60 + 10#${opening#*:}))
        latest=$((opens - 15))
        # Closed today: only midnight is the limit, because the authorization is for today.
        if ((closed)); then latest=$((23 * 60 + 50)); fi
        echo "Manutenção excepcional, somente para esta execução ($today)."
        if ((until > opens)); then echo "ATENÇÃO: a abertura configurada é $opening. Nada será gravado entre $opening e a volta dos serviços."; fi
    fi
    ((until <= latest)) || fail "--devolver-ate $limit é tarde demais para hoje; use no máximo $(printf '%02d:%02d' $((latest / 60)) $((latest % 60)))."
    ((now >= 15)) || fail 'aguarde 00:15, para a gravação da noite terminar.'
    ((until - now >= 30)) || fail "faltam menos de 30 minutos para $limit, quando os serviços precisam voltar. Execute depois de 00:15."
    ((!condensed || until - now >= 75)) || fail "a bateria condensada precisa de pelo menos 75 minutos até $limit; nada foi parado."
    ((!improvements || until - now >= 100)) || fail "a sequência de otimizações precisa de pelo menos 100 minutos até $limit; nada foi parado. Rode etapas separadas com --etapa."
    ((!battery || until - now >= 120)) || fail "a bateria precisa de pelo menos 120 minutos até $limit; nada foi parado."
    deadline=$((EPOCHSECONDS + (until - now) * 60))
    echo "Serviços parados no máximo até $limit (horário da arena); às $limit o teste é encerrado, mesmo incompleto."
fi

# One password, now. Every use of sudo happens before the first measurement; after
# that the guardian, which is already root, brings the services back.
if ((${#units[@]})); then sudo -v || fail 'sudo não autorizado; nada foi parado.'; fi
.venv/bin/python -c 'import playwright' 2>/dev/null || uv pip install --python .venv/bin/python playwright==1.57.0
# With remote browsers, none is needed here.
[[ $browser ]] || .venv/bin/python -m playwright install chromium
[[ -d frontend/node_modules ]] || (cd frontend && npm ci)
(cd frontend && npm run build)  # dist/ is not versioned; the comparison builds its own copies

mkdir -p storage/benchmarks
out=$(mktemp -d "$PWD/storage/benchmarks/comparativo-XXXXXXXX")
report=$PWD/storage/benchmarks/$(basename "$out").tar.gz
mkdir "$out/tmp"
# Temporary videos on the real disk, never in a RAM-backed /tmp.
export TMPDIR=$out/tmp
status=$out/etapas.tsv
printf 'etapa\tresultado\tsegundos\n' >"$status"
if ((battery)) && [[ $browser ]]; then
    .venv/bin/python infrastructure/scripts/verificar-navegador.py --browser "$browser" --report "$out/navegador.json" 9>&- ||
        fail 'o navegador remoto não serve para a medição (veja acima); nada foi parado.'
fi
stopped=0 running=
# Arguments: pid of this script, file that announces a normal end, file that proves
# the guardian runs, deadline (epoch seconds), services.
# systemd expands ${name}, $$ and percent signs in commands: do not use them here.
guardian='pid=$1 done=$2 ready=$3 deadline=$4; shift 4
# Start time of the process, empty if it ended: a zombie or a reused pid is not it.
started() { awk "\$3 != \"Z\" {print \$22}" "/proc/$pid/stat" 2>/dev/null; }
over() { [[ -z $first || -e $done || $(started) != "$first" ]]; }
first=$(started)
: >"$ready" || exit 1
# The wall clock, so that a suspended computer does not postpone the deadline.
until over || ((EPOCHSECONDS >= deadline)); do sleep 2; done
if ! over; then
    echo "Prazo atingido: encerrando o teste."
    kill -TERM "$pid"
    for _ in {1..45}; do over && break; sleep 2; done
fi
for unit in "$@"; do
    for _ in {1..12}; do systemctl start "$unit" && break; sleep 5; done
    if systemctl is-active --quiet "$unit"; then echo "Religado: $unit"; else echo "NÃO VOLTOU: $unit"; fi
done'
family() { local child; for child in $(pgrep -P "$1"); do echo "$child"; family "$child"; done; }
# The stage gets 15 seconds to close what it opened; whatever is left is killed.
end_stage() {
    [[ -n $running ]] || return 0
    local members i
    members="$running $(family "$running")"
    kill -TERM "$running" 2>/dev/null
    for ((i = 0; i < 15; i++)); do kill -0 "$running" 2>/dev/null || break; sleep 1; done
    kill -KILL $members $(family "$running") 2>/dev/null
    wait "$running" 2>/dev/null
    running=
}
finish() {
    local rc=$?
    trap - EXIT INT TERM HUP
    set +e
    end_stage
    if ((stopped)); then
        : >"$out/religar"  # the guardian does it, without asking for a password
        for unit in "${units[@]}"; do
            for _ in {1..60}; do systemctl is-active --quiet "$unit" && break; sleep 1; done
            systemctl is-active --quiet "$unit" || { echo "ATENÇÃO: $unit não voltou; execute: sudo systemctl start $unit" >&2; rc=1; }
        done
    fi
    if ((condensed + battery)); then
        {
            printf 'serviço\tantes\tdepois\n'
            for unit in arena-api arena-admin arena-recorder arena-maintenance; do
                printf '%s\t%s\t%s\n' "$unit" "$([[ " ${units[*]} " == *" $unit "* ]] && echo ativo || echo inativo)" "$(systemctl is-active --quiet "$unit" && echo ativo || echo inativo)"
            done
        } >"$out/servicos.tsv"
        # The services are already back: the report never delays them.
        .venv/bin/python infrastructure/scripts/relatorio-$( ((battery)) && echo bateria || echo condensado).py "$out" || ((rc)) || rc=1
    fi
    # Curated reports only: no video, no raw logs.
    (cd "$out" && find . -type f \( -name '*.md' -o -name '*.json' -o -name '*.tsv' -o -name '*.txt' \) ! -path './tmp/*' ! -path '*/logs/*' -print0 | tar --null -czf "$report" -T -)
    rm -rf -- "$out/tmp"
    echo; column -t -s $'\t' "$status" 2>/dev/null || cat "$status"
    echo "Relatório para enviar: $report"
    exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

port_open() { (exec 3<>/dev/tcp/127.0.0.1/8554) 2>/dev/null; }
if ! port_open; then
    echo 'Iniciando o MediaMTX do projeto (sudo).'
    sudo docker start arena-replay-mediamtx >/dev/null 2>&1 || sudo docker compose up -d
    for _ in {1..20}; do if port_open; then break; fi; sleep 1; done
    port_open || fail 'MediaMTX não respondeu em 127.0.0.1:8554.'
fi
if ((${#units[@]})); then
    # The guardian belongs to systemd, runs as root and starts before anything is
    # stopped. It brings the services back when this script ends for any reason:
    # success, error, Ctrl+C, closed terminal, kill -9, expired sudo or the deadline.
    sudo systemd-run --quiet --collect --property=Type=exec --unit="rejogada-religar-$$" /bin/bash -c "$guardian" religar "$$" "$out/religar" "$out/vigia" "$deadline" "${units[@]}" ||
        fail 'não foi possível garantir a volta dos serviços; nada foi parado.'
    # Only stop anything after the guardian proves that it runs and sees this folder.
    for _ in {1..20}; do [[ -e $out/vigia ]] && break; sleep .5; done
    [[ -e $out/vigia ]] || fail 'o vigia dos serviços não respondeu; nada foi parado.'
    stopped=1
    sudo systemctl stop "${units[@]}"
    # An order may have arrived since the first check.
    if [[ $exceptional ]]; then idle >/dev/null || fail 'um pedido chegou durante a preparação; os serviços serão religados.'; fi
fi

{
    date -Is; uname -sr; nproc; grep -m1 'model name' /proc/cpuinfo; ffmpeg -version | head -1
    git log -1 --format='%H %s'; cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null || true
} >"$out/maquina.txt"

failures=0
stage() {
    local name=$1 begun=$SECONDS rc=0; shift
    echo; echo "== $name =="
    # In the background: bash only answers a signal at once while it waits like this.
    .venv/bin/python "$@" --report "$out/$name" 9>&- </dev/null &
    running=$!
    wait "$running" || rc=$?
    running=
    # 1 = measured, with a target missed or a failed scenario; the report says which.
    if ((rc == 130 || rc == 143)); then exit "$rc"; fi
    if ((rc)); then failures=1; fi
    printf '%s\t%s\t%s\n' "$name" "$([[ $rc == 0 ]] && echo OK || echo "REVISAR ($rc)")" "$((SECONDS - begun))" >>"$status"
    sleep $((quick || condensed || improvements || battery || ${#step} ? 5 : 60))
}
compare=infrastructure/playwright/comparativo.py
ages=infrastructure/playwright/idades.py
base=referencia=12f6a5e
scope=(--encoder "$encoder" --scope 'Medido no servidor físico, com câmeras, vídeo e pagamentos sintéticos.')
rates=(--version "$base" --version atual=HEAD --version t50=HEAD,SEEK_INTERVAL_MS=50 --version t200=HEAD,SEEK_INTERVAL_MS=200)

if [[ $browser ]]; then scope+=(--browser "$browser"); fi
pair=(--version "$base" --version atual=HEAD)

if ((cold)); then
    stage 3-cache-frio "$compare" "${scope[@]}" --version "$base" --version anterior=61915a3 --version atual=HEAD --users 4 8 16 --cache frio --rounds 2 --pause 20
    exit "$failures"
fi
if ((condensed)); then
    # Fixed commits: the scripts may change after 1abb05f, the product did not.
    fixed=(--version "$base" --version atual=1abb05f)
    first=("$compare" "${scope[@]}" --version "$base" --version anterior=cf07a7f --version atual=1abb05f --users 4 --cache frio --rounds 1 --pause 10)
    same=("$compare" "${scope[@]}" "${fixed[@]}" --scenario equivalente --users 4 --cache frio --rounds 1 --pause 10)
    load=("$compare" "${scope[@]}" "${fixed[@]}" --users 8 16 --skip 8:quente --rounds 1 --pause 20)
    finish_by=$((EPOCHSECONDS + 7200))
    if ((deadline && deadline - 300 < finish_by)); then finish_by=$((deadline - 300)); fi
    # Everything once first; only then, with the time left, what needs confirming.
    stage 1-quatro-original "${first[@]}"
    stage 2-quatro-equivalente "${same[@]}"
    stage 3-carga "${load[@]}"
    again() { if [[ -e $out/$1/resultado.json ]]; then stage "$1-repeticao" "${@:2}" --repeat-of "$out/$1" --finish-by "$finish_by"; fi; }
    again 2-quatro-equivalente "${same[@]}"
    again 1-quatro-original "${first[@]}"
    again 3-carga "${load[@]}"
    exit 0  # the final report decides
fi
# One group of improvements at a time, on the same code: only the settings change.
# The video part of 97d7723 is the one of 1abb05f, already measured on 2026-12-31.
improved=0296e77
second=ARENA_PREVIEW_PRIORITY=1,ARENA_PREVIEW_LANES=2
everything=$second,ARENA_PREVIEW_PAIR=1,ARENA_PREVIEW_BACKLOG=1,ARENA_MEDIA_TOTAL_MBPS=28,ARENA_MEDIA_PREVIEW_MBPS=28,ARENA_MEDIA_DOWNLOAD_MBPS=28
optimization() {
    case $1 in
    capacidade) stage capacidade infrastructure/scripts/medir-capacidade.py --encoder "$encoder" ;;
    preparo) stage preparo infrastructure/scripts/medir-preparo.py --encoder "$encoder" --version "$improved" ;;
    # About 30 purchases an hour, while 16 people choose: a full evening, not a stress test.
    comercial) stage comercial "$compare" "${scope[@]}" --version anterior=97d7723 --version filas=e6ea42f --version "concorrencia=$improved,$second" --version "conjunto=$improved,$everything" --users 16 --cache frio --rounds 1 --buyers 1 --export-pause 110 --pause 10 ;;
    extremo) stage extremo "$compare" "${scope[@]}" --version anterior=97d7723 --version filas=e6ea42f --version "conjunto=$improved,$everything" --users 16 --cache frio --rounds 1 --pause 10 ;;
    pronto) stage pronto "$compare" "${scope[@]}" --version "conjunto=$improved,$everything" --users 16 --cache preparado --rounds 1 --pause 10 ;;
    esac
    if [[ $1 =~ ^(comercial|extremo|pronto)$ && -e $out/$1/resultado.json ]]; then
        .venv/bin/python infrastructure/scripts/analisar-carga.py "$out/$1/resultado.json" >"$out/$1/trabalho.md"
        cat "$out/$1/trabalho.md"
    fi
}
if ((battery)); then
    # The approved bandwidth: 28 Mbps, or 36 while R2 sends nothing (here there is no R2).
    final=final=$improved,$second,ARENA_PREVIEW_PAIR=1,ARENA_PREVIEW_BACKLOG=1,ARENA_MEDIA_TOTAL_MBPS=28,ARENA_MEDIA_PREVIEW_MBPS=36,ARENA_MEDIA_DOWNLOAD_MBPS=36,ARENA_MEDIA_BORROW_R2=1
    both=(--version anterior=97d7723 --version "$final")
    finish_by=$((EPOCHSECONDS + length * 60))
    if ((deadline && deadline - 240 < finish_by)); then finish_by=$((deadline - 240)); fi
    declare -A cost=([capacidade]=330 [preparo]=1200 [banda]=360 [8-frio]=850 [16-frio]=1070 [16-parcial]=890 [16-preparado]=610 [16-extremo]=1190 [recuperacao]=680)
    # A stage only begins if it should end in time; its first round corrects the estimate.
    fit() {
        local name=$1 round=${2:-} begun=$SECONDS; shift 2
        if ((EPOCHSECONDS + cost[$name] > finish_by)); then
            printf '%s\tNÃO COUBE NO TEMPO\t0\n' "$name${round:+-r$round}" >>"$status"
            return 0
        fi
        stage "$name${round:+-r$round}" "$@" ${round:+--round "$round"}
        cost[$name]=$(((SECONDS - begun) * 21 / 20))
    }
    hourly=(--orders-every 120)  # 30 purchases an hour
    visit() {
        case $1 in
        8-frio) fit "$1" "$2" "$compare" "${scope[@]}" "${both[@]}" --users 8 --cache frio --rounds 1 --orders 3 "${hourly[@]}" --pause 10 ;;
        16-frio) fit "$1" "$2" "$compare" "${scope[@]}" "${both[@]}" --users 16 --cache frio --rounds 1 --orders 3 "${hourly[@]}" --pause 10 ;;
        16-parcial) fit "$1" "$2" "$compare" "${scope[@]}" "${both[@]}" --users 16 --cache parcial --rounds 1 --orders 3 "${hourly[@]}" --pause 10 ;;
        16-preparado) fit "$1" "$2" "$compare" "${scope[@]}" "${both[@]}" --users 16 --cache preparado --rounds 1 --orders 2 "${hourly[@]}" --pause 10 ;;
        # 8 a minute for 5 minutes. Not downloaded: 26 Mbps of downloads would measure the band.
        16-extremo) fit "$1" "$2" "$compare" "${scope[@]}" "${both[@]}" --users 16 --cache frio --rounds 1 --orders 40 --orders-every 7.5 --no-download --pause 10 ;;
        esac
    }
    # Everything once, what matters most first; then the repetitions, while they fit.
    visit 16-frio 1
    visit 16-preparado 1
    fit preparo '' infrastructure/scripts/medir-preparo.py --encoder "$encoder" --version "$improved"
    visit 16-extremo 1
    fit capacidade '' infrastructure/scripts/medir-capacidade.py --encoder "$encoder"
    fit recuperacao '' "$compare" "${scope[@]}" --version "$final" --overload --rounds 1 --cache frio --pause 5
    visit 16-parcial 1
    fit banda '' infrastructure/scripts/medir-banda.py --encoder "$encoder" --version "$improved"
    visit 8-frio 1
    visit 16-frio 2
    visit 16-preparado 2
    visit 16-extremo 2
    visit 16-parcial 2
    visit 16-frio 3
    visit 8-frio 2
    exit "$failures"
fi
if ((improvements)); then
    for name in capacidade preparo comercial extremo pronto; do optimization "$name"; done
    exit "$failures"
fi
case $step in
a)
    stage a-alcas infrastructure/playwright/alcas.py
    stage a-navegador infrastructure/playwright/homologar.py --optimized --encoder "$encoder" --speculative
    stage a-aceleracao infrastructure/scripts/medir-aceleracao.py --encoder "$encoder"
    stage a-cameras "$compare" "${scope[@]}" --version atual=HEAD --users 1 --rounds 1 --cache frio --no-exports
    ;;
b)
    three=(--version "$base" --version anterior=cf07a7f --version atual=HEAD)
    stage b-original "$compare" "${scope[@]}" "${three[@]}" --users 4 --cache frio --rounds 2 --pause 10
    stage b-equivalente "$compare" "${scope[@]}" "${three[@]}" --scenario equivalente --users 4 --cache frio --rounds 2 --pause 10
    ;;
c)
    stage c-carga "$compare" "${scope[@]}" "${pair[@]}" --users 4 8 16 --rounds 2 --pause 20
    stage c-idades "$ages" "${scope[@]}" --users 4 16 --ages 23 36
    ;;
*) if [[ $step ]]; then optimization "$step"; fi ;;
esac
if [[ $step ]]; then exit "$failures"; fi
stage 1-funcional infrastructure/playwright/alcas.py
stage 1-antigas infrastructure/playwright/antigas.py
stage 2-requisicoes infrastructure/playwright/requisicoes.py --encoder "$encoder"
if ((quick)); then
    stage 3-comparativo "$compare" "${scope[@]}" "${pair[@]}" --users 1 4 --rounds 2 --pause 5
    stage 6-idades "$ages" "${scope[@]}" --users 1 4 --ages 23 36
else
    # Three rounds: a difference only counts when it is larger than the variation between them.
    stage 3-comparativo "$compare" "${scope[@]}" "${pair[@]}" --users 1 4 8 16 --rounds 3 --long-minutes 10 --pause 60
    stage 4-celular-lento "$compare" "${scope[@]}" "${pair[@]}" --users 1 4 --rounds 3 --network 4g-lento --cpu-slowdown 4 --pause 10
    stage 5-frequencias "$compare" "${scope[@]}" "${rates[@]}" --users 1 --rounds 2 --cpu-slowdown 4 --no-exports --pause 10
    stage 6-idades "$ages" "${scope[@]}"
    stage 7-mesmo-wifi "$compare" "${scope[@]}" "${pair[@]}" --users 16 --rounds 2 --shared-ip --pause 30
fi
if ((r2)); then
    stage 8-r2 "$compare" "${scope[@]}" "${pair[@]}" --users 1 4 8 16 --rounds 2 --r2-test --pause 30
    stage 9-r2-idades "$ages" "${scope[@]}" --users 1 8 --ages 23 36 --r2-test
fi
exit "$failures"
