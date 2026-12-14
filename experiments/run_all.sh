#!/usr/bin/env bash
# All experiment runs. Usage: experiments/run_all.sh notes orgzly
#
# Cheap configurations (C0 Monkey, C2, C3 on the small model) run first for every
# app; C4 (large-model verifier) runs last, so that a credit limit hit late in the
# schedule only affects the most expensive runs. A run whose summary already exists
# in logs/runs is skipped, so the script can be restarted after an interruption
# (and so adding C5 later did not re-run anything).
set -u
cd "$(dirname "$0")/.."
PY=.venv/bin/python

done_already() {  # app build cfg run
  compgen -G "logs/runs/${1}_${2}_${3}_r${4}_*/summary.json" > /dev/null
}

one() {  # app build cfg run
  if done_already "$@"; then echo "skip $*"; return; fi
  echo "=== $(date +%H:%M) $*"
  $PY run.py --app "$1" --build "$2" --config "$3" --run "$4" || echo "FAILED $*"
}

phase() {  # configs...
  for app in $APPS; do
    for run in 0 1 2; do
      for cfg in "$@"; do one "$app" buggy "$cfg" "$run"; done
    done
    # clean builds: one run per LLM configuration (false reports)
    for cfg in "$@"; do
      [ "$cfg" = C0 ] || one "$app" clean "$cfg" 0
    done
  done
}

APPS="$*"
phase C0 C2 C3
phase C4
# C5 was added after the main experiments (verifier also sees intermediate screens).
phase C5
echo "=== $(date +%H:%M) all done"
