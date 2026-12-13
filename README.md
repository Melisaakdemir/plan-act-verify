# Plan, Act, Verify

A cost-aware LLM agent with an explicit test oracle for Android GUI testing.
Agentic AI course project, Boğaziçi University — Melisa Akdemir.

The agent tests an Android app through its accessibility tree. A **planner** proposes
one functional test goal at a time, an **executor** pursues it one action at a time
(ReAct-style), and a separate **verifier** sub-agent judges whether the app behaved
correctly, optionally taking up to two checking actions (for example, restarting the
app to see whether data persisted) before it reports a bug. A logcat **crash monitor**
catches crashes without any LLM call.

```
planner ──goal──▶ executor ──action──▶ tools ──▶ emulator
                     ▲   inner loop: new screen + feedback   │
                     └───────────────────────────────────────┘
goal ends ──▶ verifier ──(check actions)──▶ tools      crash monitor (logcat)
                  └──▶ report_bug
```

## Configurations

| ID | Configuration | Purpose |
|----|---------------|---------|
| C0 | Monkey | random baseline |
| C2 | planner + executor, no verifier (executor flags bugs itself) | ablation |
| C3 | full agent, all roles on `claude-haiku-5-5` | main system |
| C4 | full agent, verifier on `claude-sonnet-5-5` | cost–accuracy |

Same action budget (150) and 3 runs per app for every configuration (`config.yaml`).

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Android: install Android Studio, create an arm64 emulator (the experiments used "Medium Phone", API 37), start it, and check
`~/Library/Android/sdk/platform-tools/adb devices`. The code finds `adb` there or via
`ANDROID_HOME`.

Claude API credentials: `ant auth login`, or set `ANTHROPIC_API_KEY`.

## Run

Offline demo — simulated notes app, no emulator, no API:

```bash
.venv/bin/python run.py --config C3 --fake --llm mock --budget 40
```

Real experiment (after the app is listed under `apps:` in `config.yaml`):

```bash
.venv/bin/python run.py --config C3 --app notes --build buggy --run 0
```

`--live` prints every plan, action, verdict and report as it happens (see `DEMO.md`).
`--llm replay` reruns a finished experiment from the response cache at no cost.
All runs: `experiments/run_all.sh`. Tests: `.venv/bin/python -m pytest -q tests`.

## Evaluate

```bash
.venv/bin/python analysis/analyze.py labels   # then fill matched_bug in analysis/labels.csv
.venv/bin/python analysis/analyze.py score    # tables + figures in analysis/out/
```

Ground truth is `bugs/injected.csv`, fixed before any experiment run.

## Layout

| Path | Contents |
|------|----------|
| `pav/screen.py` | accessibility-tree → numbered text screen (`get_screen`) |
| `pav/tools.py` | `click`, `long_click`, `type_text`, `scroll`, `back`, `restart_app`, `report_bug` |
| `pav/agent.py` | planner, executor, verifier; inner and outer loops |
| `pav/prompts.py` | system prompts and JSON schemas |
| `pav/llm.py` | Claude API, response cache, mock, token and cost accounting |
| `pav/monitor.py` | logcat crash monitor |
| `pav/monkey.py` | Monkey baseline |
| `pav/fake.py` | simulated notes app for tests and offline demos |
| `run.py` | one run → `logs/runs/<run_id>/{events.jsonl,summary.json}` |
| `analysis/analyze.py` | labels, metrics, figures |
