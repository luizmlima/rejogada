#!/usr/bin/env bash
# Explicitly isolated benchmark; interrupts the local pilot services.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ ${1:-} != --allow-interrupt || $# != 3 || ! ${2:-} =~ ^(4|8|16)$ || ! ${3:-} =~ ^(1|2|4)$ ]]; then
    echo 'Usage: bash infrastructure/scripts/benchmark-payment.sh --allow-interrupt 8 2' >&2
    echo 'Stops active pilot services temporarily. Never use during real recording.' >&2
    exit 2
fi
[[ -x .venv/bin/python ]] || { echo 'Missing project venv' >&2; exit 1; }
[[ ! -L storage ]] || { echo 'Unexpected storage symlink' >&2; exit 1; }
clients=$2
purchases=$3
output=$(mktemp -d "$PWD/storage/benchmarks/payment-XXXXXXXX" 2>/dev/null || { mkdir -p storage/benchmarks; mktemp -d "$PWD/storage/benchmarks/payment-XXXXXXXX"; })
report=/tmp/rejogada-benchmark-pix-${clients}-${purchases}.tar.gz
if [[ -e $report || -L $report ]]; then
    echo "Report already exists: $report; copy it before running again." >&2
    exit 1
fi
sudo -v
sudo systemctl start docker
sudo docker compose up -d
units=()
for unit in arena-api arena-admin arena-recorder arena-maintenance; do
    if systemctl is-active --quiet "$unit"; then
        units+=("$unit")
    fi
done
restore() {
    local rc=$?
    trap - EXIT
    if ((${#units[@]})); then
        sudo systemctl start "${units[@]}" || rc=1
    fi
    exit "$rc"
}
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if ((${#units[@]})); then sudo systemctl stop "${units[@]}"; fi
rc=0
.venv/bin/python -m recorder.benchmark --minutes 15 --size 1920x1080 --fps 30 \
    --bitrate-mbps 4 --preview-clients "$clients" --purchase-clients "$purchases" --payment-delay 20 --optimized --dual-stream --encoder vaapi \
    --output "$output" || rc=$?
# The freshly allocated directory contains this run only. Archive no video data.
(
    cd "$output"
    find . -mindepth 2 -maxdepth 2 -type f \( -name '*.json' -o -name '*.csv' -o -name '*.log' \) -print0 |
        tar --null -czf "$report" -T -
)
printf '\nReport: %s\nSynthetic data: %s\n' "$report" "$output"
exit "$rc"
