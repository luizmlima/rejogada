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
  --allow-interrupt   para e depois religa os serviços arena-* desta máquina;
                      sem esta opção o teste recusa rodar com eles ativos
  --r2-test           acrescenta o R2 real, somente bucket rejogada-homologacao vazio
  --cpu               usa CPU em vez de VAAPI
T
    exit 2
}
quick=0 interrupt=0 r2=0 encoder=vaapi
for option in "$@"; do
    case $option in
        --rapido) quick=1 ;; --allow-interrupt) interrupt=1 ;; --r2-test) r2=1 ;; --cpu) encoder=cpu ;; *) usage ;;
    esac
done
fail() { echo "ERRO: $*" >&2; exit 1; }
[[ $EUID != 0 ]] || fail 'execute com a conta normal; sudo só é pedido se for preciso parar serviços.'
[[ $(uname -s) == Linux ]] || fail 'somente Linux.'
for tool in git ffmpeg ffprobe npm tar flock pgrep; do command -v "$tool" >/dev/null || fail "falta o programa $tool."; done
# Capture first: with pipefail, grep -q would close the pipe on ffmpeg.
encoders=$(ffmpeg -hide_banner -encoders 2>/dev/null)
[[ $encoders == *libwebp* ]] || fail 'este FFmpeg não tem libwebp, necessário para as miniaturas.'
[[ $encoder == cpu || -r /dev/dri/renderD128 && -w /dev/dri/renderD128 ]] || fail 'sem acesso a /dev/dri/renderD128 (grupo render); corrija ou use --cpu.'
[[ ! -L storage ]] || fail 'storage não pode ser um link.'
git rev-parse --verify -q '12f6a5e^{commit}' >/dev/null || fail 'commit 12f6a5e ausente; use um clone completo do repositório.'
[[ -z $(git status --porcelain) ]] || fail 'há alterações locais; use um clone limpo para o resultado ser reproduzível.'
exec 9>"/tmp/rejogada-comparativo-$UID.lock"
flock -n 9 || fail 'outro comparativo está em execução.'

# --- dependências do teste, somente dentro deste clone ---
if [[ ! -x .venv/bin/python ]]; then
    command -v uv >/dev/null || fail 'falta o uv para criar o ambiente deste clone.'
    uv sync --frozen
fi
.venv/bin/python -c 'import playwright' 2>/dev/null || uv pip install --python .venv/bin/python playwright==1.57.0
.venv/bin/python -m playwright install chromium
[[ -d frontend/node_modules ]] || (cd frontend && npm ci)
(cd frontend && npm run build)  # dist/ is not versioned; the comparison builds its own copies

units=()
for unit in arena-api arena-admin arena-recorder arena-maintenance; do
    if systemctl is-active --quiet "$unit" 2>/dev/null; then units+=("$unit"); fi
done
if ((${#units[@]})) && ! ((interrupt)); then
    fail "serviços ativos: ${units[*]}. Faça o teste sem partidas nem pedidos e acrescente --allow-interrupt (eles são religados ao final)."
fi

mkdir -p storage/benchmarks
out=$(mktemp -d "$PWD/storage/benchmarks/comparativo-XXXXXXXX")
report=$PWD/storage/benchmarks/$(basename "$out").tar.gz
mkdir "$out/tmp"
# Temporary videos on the real disk, never in a RAM-backed /tmp.
export TMPDIR=$out/tmp
status=$out/etapas.tsv
printf 'etapa\tresultado\tsegundos\n' >"$status"
stopped=0 running=
# Arguments: pid of this script, file that announces a normal end, services.
# systemd expands ${name}, $$ and percent signs in commands: do not use them here.
guardian='pid=$1 done=$2; shift 2
# Start time of the process, empty if it ended: a zombie or a reused pid is not it.
started() { awk "\$3 != \"Z\" {print \$22}" "/proc/$pid/stat" 2>/dev/null; }
first=$(started)
for ((i = 0; i < 21600; i++)); do  # 12 hours at most, even if the test hangs
    [[ -z $first || -e $done || $(started) != "$first" ]] && break
    sleep 2
done
for unit in "$@"; do
    for _ in {1..5}; do systemctl start "$unit" && break; sleep 5; done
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
    # success, error, Ctrl+C, closed terminal, kill -9 or an expired sudo.
    sudo systemd-run --quiet --collect --unit="rejogada-religar-$$" /bin/bash -c "$guardian" religar "$$" "$out/religar" "${units[@]}" ||
        fail 'não foi possível garantir a volta dos serviços; nada foi parado.'
    stopped=1
    sudo systemctl stop "${units[@]}"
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
    sleep $((quick ? 5 : 60))
}
compare=infrastructure/playwright/comparativo.py
ages=infrastructure/playwright/idades.py
base=referencia=12f6a5e
scope=(--encoder "$encoder" --scope 'Medido no servidor físico, com câmeras, vídeo e pagamentos sintéticos.')
rates=(--version "$base" --version atual=HEAD --version t50=HEAD,SEEK_INTERVAL_MS=50 --version t200=HEAD,SEEK_INTERVAL_MS=200 --version d150=HEAD,HOLD_MS=150 --version d500=HEAD,HOLD_MS=500)

pair=(--version "$base" --version atual=HEAD)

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
