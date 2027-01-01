#!/usr/bin/env bash
# Medições no servidor físico, sempre com câmeras, vídeo e pagamentos sintéticos.
# Execute em um clone separado da instalação, com a conta normal (sem sudo).
# Leia docs/benchmarks/README.md antes.
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")/../.."
usage() {
    cat >&2 <<'T'
Uso: bash infrastructure/benchmarks/benchmark.sh MODO [opções]

Modos
  rapido              cerca de 30 minutos: compras com 16 pessoas (a versão homologada
                      contra a atual), divisão da banda e recuperação após sobrecarga
  cenario NOME        só um: compras, banda, recuperacao, preparo, capacidade, 8-frio,
                      16-frio, 16-parcial, 16-preparado, 16-extremo ou r2
                      (r2 usa o R2 real, somente o bucket rejogada-homologacao vazio)
  completo            todos, uma vez, e os mais importantes de novo enquanto couber
                      (precisa de 120 minutos até o prazo)

Opções
  --duracao MIN       nenhuma medição começa se não couber neste tempo (padrão 150)
  --navegador ws://127.0.0.1:PORTA
                      navegadores em outra máquina, por túnel SSH: o servidor deixa de
                      medir o próprio teste
  --allow-interrupt   para e depois religa os serviços arena-* desta máquina;
                      sem esta opção o teste recusa rodar com eles ativos
  --devolver-ate HH:MM
                      horário da arena em que os serviços voltam mesmo que o teste
                      não tenha terminado (padrão 14:00)
  --manutencao-excepcional AAAA-MM-DD
                      permite rodar fora da janela habitual somente na data informada, que
                      precisa ser hoje. Exige --devolver-ate e recusa se houver gravação
                      ou pedido em andamento. Não muda nenhum horário da arena
  --arena-fechada     com a opção anterior: a arena não abre hoje, então o prazo pode
                      passar da abertura. NADA É GRAVADO enquanto o teste durar
  --cpu               usa CPU em vez de VAAPI
T
    exit 2
}
mode=${1:-} scenario= length=150 interrupt=0 encoder=vaapi limit= exceptional= closed=0 storage= browser=
case $mode in
    rapido) need=40 ;;
    completo) need=120 ;;
    cenario)
        need=30 scenario=${2:-}
        [[ $scenario =~ ^(compras|banda|recuperacao|preparo|capacidade|8-frio|16-(frio|parcial|preparado|extremo)|r2)$ ]] || usage
        shift ;;
    *) usage ;;
esac
shift
while (($#)); do
    case $1 in
        --devolver-ate) shift; limit=${1:-} ;;
        --duracao) shift; length=${1:-}; [[ $length =~ ^[1-9][0-9]{1,2}$ ]] || usage ;;
        --navegador) shift; browser=${1:-}; [[ $browser =~ ^ws://127\.0\.0\.1:[0-9]{2,5}/?$ ]] || usage ;;
        --manutencao-excepcional) shift; exceptional=${1:-}; [[ $exceptional =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || usage ;;
        --arena-fechada) closed=1 ;; --allow-interrupt) interrupt=1 ;; --cpu) encoder=cpu ;; *) usage ;;
    esac
    shift || usage
done
# The exceptional deadline is always chosen by the operator, never assumed.
[[ -z $exceptional || $limit ]] || usage
[[ $exceptional ]] || ((closed == 0)) || usage
limit=${limit:-14:00}
[[ $limit =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || usage
fail() { echo "ERRO: $*" >&2; exit 1; }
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
# The version homologated on 2026-12-31, with the settings it needed then.
reference=0296e77
git rev-parse --verify -q "$reference^{commit}" >/dev/null || fail "commit $reference ausente; use um clone completo do repositório."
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
idle() { .venv/bin/python infrastructure/benchmarks/verificar-ocioso.py --storage "$storage" $( ((closed)) && echo --arena-fechada); }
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
    ((until - now >= need)) || fail "o modo $mode precisa de pelo menos $need minutos até $limit, quando os serviços voltam; nada foi parado."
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
out=$(mktemp -d "$PWD/storage/benchmarks/medicao-XXXXXXXX")
report=$PWD/storage/benchmarks/$(basename "$out").tar.gz
mkdir "$out/tmp"
# Temporary videos on the real disk, never in a RAM-backed /tmp.
export TMPDIR=$out/tmp
status=$out/etapas.tsv
printf 'etapa\tresultado\tsegundos\n' >"$status"
if [[ $browser ]]; then
    .venv/bin/python infrastructure/benchmarks/verificar-navegador.py --browser "$browser" --report "$out/navegador.json" 9>&- ||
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
    {
        printf 'serviço\tantes\tdepois\n'
        for unit in arena-api arena-admin arena-recorder arena-maintenance; do
            printf '%s\t%s\t%s\n' "$unit" "$([[ " ${units[*]} " == *" $unit "* ]] && echo ativo || echo inativo)" "$(systemctl is-active --quiet "$unit" && echo ativo || echo inativo)"
        done
    } >"$out/servicos.tsv"
    # The services are already back: the report never delays them.
    .venv/bin/python infrastructure/benchmarks/relatorio.py "$out" || ((rc)) || rc=1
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
    sleep 5
}
compare=infrastructure/benchmarks/comparativo.py
scope=(--encoder "$encoder" --scope 'Medido no servidor físico, com câmeras, vídeo e pagamentos sintéticos.')
if [[ $browser ]]; then scope+=(--browser "$browser"); fi
# The approved bandwidth: 28 Mbps, or 36 while R2 sends nothing (here there is no R2).
before=homologada=$reference,ARENA_PREVIEW_PRIORITY=1,ARENA_PREVIEW_LANES=2,ARENA_PREVIEW_PAIR=1,ARENA_PREVIEW_BACKLOG=1,ARENA_MEDIA_TOTAL_MBPS=28,ARENA_MEDIA_PREVIEW_MBPS=36,ARENA_MEDIA_DOWNLOAD_MBPS=36,ARENA_MEDIA_BORROW_R2=1
finish_by=$((EPOCHSECONDS + length * 60))
if ((deadline && deadline - 240 < finish_by)); then finish_by=$((deadline - 240)); fi
# Seconds measured on 2026-12-31, with some margin.
declare -A cost=([compras]=900 [banda]=420 [recuperacao]=620 [preparo]=660 [capacidade]=330 [r2]=900 [8-frio]=800 [16-frio]=840 [16-parcial]=800 [16-preparado]=550 [16-extremo]=1050)
# A stage only begins if it should end in time; its first round corrects the estimate.
fit() {
    local name=$1 round=$2 begun=$SECONDS; shift 2
    if ((EPOCHSECONDS + cost[$name] > finish_by)); then
        printf '%s\tNÃO COUBE NO TEMPO\t0\n' "$name${round:+-r$round}" >>"$status"
        return 0
    fi
    stage "$name${round:+-r$round}" "$@" ${round:+--round "$round"}
    cost[$name]=$(((SECONDS - begun) * 21 / 20))
}
measure() {
    local name=$1 round=${2:-1} load=
    case $name in
    banda | preparo | capacidade) fit "$name" '' "infrastructure/benchmarks/$name.py" --encoder "$encoder"; return ;;
    recuperacao) fit "$name" '' "$compare" "${scope[@]}" --version atual=HEAD --overload --rounds 1 --cache frio --pause 5; return ;;
    r2) fit "$name" '' "$compare" "${scope[@]}" --version atual=HEAD --users 1 4 --cache frio --rounds 1 --r2-test --pause 10; return ;;
    # A purchase every 25 s, while two visitor previews at once are common.
    compras) load='--users 16 --cache frio --orders 10 --orders-every 25' ;;
    # 30 purchases an hour: a full evening.
    8-frio) load='--users 8 --cache frio --orders 3 --orders-every 120' ;;
    16-frio) load='--users 16 --cache frio --orders 3 --orders-every 120' ;;
    16-parcial) load='--users 16 --cache parcial --orders 3 --orders-every 120' ;;
    16-preparado) load='--users 16 --cache preparado --orders 2 --orders-every 120' ;;
    # 8 a minute for 5 minutes. Not downloaded: 26 Mbps of downloads would measure the band.
    16-extremo) load='--users 16 --cache frio --orders 40 --orders-every 7.5 --no-download' ;;
    esac
    fit "$name" "$round" "$compare" "${scope[@]}" --version "$before" --version atual=HEAD $load --rounds 1 --pause 10
}
case $mode in
rapido) for name in compras banda recuperacao; do measure "$name"; done ;;
cenario) measure "$scenario" ;;
completo)
    # Everything once, what matters most first; then the repetitions, while they fit.
    for name in compras 16-frio 16-preparado 16-extremo recuperacao banda 16-parcial preparo capacidade 8-frio; do measure "$name"; done
    for name in compras 16-frio 16-parcial 16-preparado 16-extremo 8-frio; do measure "$name" 2; done ;;
esac
exit "$failures"
