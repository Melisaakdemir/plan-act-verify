#!/usr/bin/env bash
# All experiment runs. Usage: experiments/run_all.sh notes todo
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python
for app in "$@"; do
  for run in 0 1 2; do
    for cfg in C0 C2 C3 C4; do
      $PY run.py --config $cfg --app "$app" --build buggy --run $run || echo "FAILED $app $cfg $run"
    done
  done
  # clean builds: one run per configuration (false reports)
  for cfg in C2 C3 C4; do
    $PY run.py --config $cfg --app "$app" --build clean --run 0 || echo "FAILED $app clean $cfg"
  done
done
