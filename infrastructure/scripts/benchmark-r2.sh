#!/usr/bin/env bash
# Explicitly isolated benchmark; interrupts the local pilot services.
set -euo pipefail
cd "$(dirname "$0")/../.."
if [[ ${1:-} != --allow-interrupt || $# != 3 || ! ${2:-} =~ ^(4|8|16)$ || ! ${3:-} =~ ^(1|2|4)$ ]]; then
    echo 'Usage: bash infrastructure/scripts/benchmark-r2.sh --allow-interrupt 8 2' >&2
    echo 'Stops active pilot services temporarily. Never use during real recording.' >&2
    exit 2
fi
[[ -x .venv/bin/python ]] || { echo 'Missing project venv' >&2; exit 1; }
[[ ! -L storage ]] || { echo 'Unexpected storage symlink' >&2; exit 1; }
# Fail before interrupting services if the test credentials are not present.
.venv/bin/python -c 'from recorder.benchmark_cloud import test_environment; import os; test_environment(os.environ)'
clients=$2
purchases=$3
output=$(mktemp -d "$PWD/storage/benchmarks/r2-XXXXXXXX" 2>/dev/null || { mkdir -p storage/benchmarks; mktemp -d "$PWD/storage/benchmarks/r2-XXXXXXXX"; })
report=/tmp/rejogada-benchmark-r2-${clients}-${purchases}.tar.gz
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
    --bitrate-mbps 4 --preview-clients "$clients" --purchase-clients "$purchases" --payment-delay 20 --r2-test --optimized --dual-stream --encoder vaapi \
    --output "$output" || rc=$?
# Do not create an empty report if preflight failed.
if ! compgen -G "$output/run-*/summary.json" >/dev/null; then
    echo 'No summary generated; inspect the error above.' >&2
    exit 1
fi
# Report contains summary and metrics only, no raw logs or video.
(
    cd "$output"
    find . -mindepth 2 -maxdepth 2 -type f \( -name 'summary.json' -o -name 'metrics.csv' \) -print0 |
        tar --null -czf "$report" -T -
)
printf '\nReport: %s\nSynthetic data: %s\n' "$report" "$output"
exit "$rc"
