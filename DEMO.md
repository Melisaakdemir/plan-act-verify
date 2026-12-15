# Live demo (viva)

Everything runs from a normal macOS Terminal. Allow about 10 minutes in total.
Demo runs write to `logs/demo/`, so they never mix with the experiment logs in
`logs/runs/`.

## 0. Before the viva (once, at home)

```bash
cd ~/"Desktop/Second Semester Courses/Agentic AI /plan-act-verify"
.venv/bin/python -m pytest -q tests          # expect: 8 passed
```

Check that the API key file exists (`~/.config/pav/anthropic_api_key`) and that the
Console balance is above $0.50.

## 1. Start the emulator

Android Studio → Device Manager → start **Medium Phone API 37**, or:

```bash
~/Library/Android/sdk/emulator/emulator -avd Medium_Phone_API_37.0 &
```

Wait until the home screen shows, then check:

```bash
~/Library/Android/sdk/platform-tools/adb devices    # expect: emulator-5554  device
```

Place the emulator window next to the Terminal so both are visible.

## 2. Show one injected bug (about 30 s, no API cost)

```bash
~/Library/Android/sdk/platform-tools/adb install -r -g apps/notes-buggy.apk
.venv/bin/python bugs/reproduce.py notes N3
```

The script creates a checklist, checks one item, and prints the header:
`N3: header: ['2 checked items']` although only one item is checked.
Point out that this script only proves the bug exists; the agent does not know about it.
`bugs/injected.csv` lists all 12 bugs, committed before any experiment.

## 3. Run the agent live (about 4-5 min, under $0.10)

```bash
.venv/bin/python run.py --config C4 --app notes --build buggy --budget 40 --run 7 --live --logs logs/demo
```

What to point at while it runs:

| Line | Meaning |
|------|---------|
| `PLAN goal: ...` | the planner chose a test goal from the current screen |
| `ACT click[5] -- ...` | the executor's action and its reason (ReAct inner loop) |
| `VERIFY ...` | a checking action taken by the verifier |
| `VERDICT NO_BUG/BUG: ...` | the verifier's judgement on the finished goal |
| `>>> BUG REPORT` | a confirmed report |
| `>>> CRASH` | the logcat monitor caught a crash (no LLM involved) |

The run ends with a summary: actions, crashes, reports and cost in USD.
A 40-action run often, but not always, reaches the checklist bugs (N3 counter, NC crash);
LLM runs differ from one another, which is why the experiments use 3 runs per setting.
If nothing is found, that is a fair point to discuss: exploration is the bottleneck.

Cheaper alternative (all roles on the small model): `--config C3`.

`--run 7` matters: LLM answers are cached per run index, so `--run 0`/`1`/`2` would
replay the experiment's cached decisions (fast and free, but not a fresh run). Any
other index makes fresh API calls. A replay is a good fallback if the network fails.

## 4. Show the results

```bash
open analysis/out/fig_f1.png analysis/out/fig_cost_f1.png
cat analysis/out/summary_by_config.md
```

To recompute every number from the logs (no API cost):

```bash
.venv/bin/python analysis/analyze.py score
```

## If something goes wrong

- `adb devices` shows nothing: wait for the emulator to finish booting, or restart it.
- The run stops with an API error: check the key file and the Console balance.
- The emulator is slow or frozen: show the recorded video and an existing run instead:
  `ls logs/runs/` and open one `events.jsonl`, or rerun the analysis above.
- Stop a run at any time with Ctrl+C; the summary is still written.
