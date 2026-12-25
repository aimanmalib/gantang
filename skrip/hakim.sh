#!/usr/bin/env bash
# Local judge for one or more services: bash skrip/hakim.sh <folder for results> <name>... [-- --foundation]
# HEAVY is the command that runs a job on the lab machine with a folder and a named cache; it needs /cache/kit and /cache/venv there.
set -euo pipefail
cd "$(dirname "$0")/.."
out=$1; shift
names=(); while [ $# -gt 0 ] && [ "$1" != "--" ]; do names+=("$1"); shift; done; [ $# -eq 0 ] || shift
mkdir -p "$out"; out=$(cd "$out" && pwd)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
uv run --frozen --quiet python -m ukur.helaian write "$out/sheet.json" "${names[@]}"
cp ukur/hakim.py config/hakim.json "$out/sheet.json" "$work/"
value() { python3 -c 'import json,sys; print(json.load(open("config/hakim.json"))[sys.argv[1]])' "$1"; }
"${HEAVY:-berat}" --hanya kolam --resepi node-bina --cache "$(value cache)" --cpu "$(value cpu)" --mem-gb "$(value memory_gb)" --rangkaian \
  --dari "$work" --ke "$out/lab" -- "OMP_NUM_THREADS=$(value cpu) HOME=/tmp /cache/venv/bin/python hakim.py sheet.json hakim.json \$KELUAR/scores.json $*"
# Several runs may end together; the record of the day is one file.
flock "state/hakim-rekod.lock" uv run --frozen --quiet python -m ukur.helaian keep "$out/sheet.json" "$out/lab/scores.json"
