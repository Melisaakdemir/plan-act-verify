"""Run one experiment: python run.py --config C3 --app notes --build buggy --run 0

Offline demo (no emulator, no API):
    python run.py --config C3 --fake --llm mock --budget 40
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from pav.agent import AgentConfig, PlanActVerifyAgent  # noqa: E402
from pav.llm import LLM  # noqa: E402
from pav.runlog import RunLog  # noqa: E402
from pav.tools import ToolLayer  # noqa: E402


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="C0 | C2 | C3 | C4 | C5")
    ap.add_argument("--app", default="fake")
    ap.add_argument("--build", default="buggy", choices=["buggy", "clean"])
    ap.add_argument("--run", type=int, default=0, help="run index (0, 1, 2)")
    ap.add_argument("--llm", default=None, help="override llm.mode: real | mock | replay")
    ap.add_argument("--budget", type=int, default=None)
    ap.add_argument("--fake", action="store_true", help="use the simulated notes app")
    ap.add_argument("--fake-bugs", default="data_loss,wrong_count,crash_delete")
    ap.add_argument("--no-install", action="store_true")
    ap.add_argument("--logs", default=str(ROOT / "logs" / "runs"))
    ap.add_argument("--live", action="store_true", help="print each step (for demos)")
    a = ap.parse_args(argv)

    cfg = yaml.safe_load(open(ROOT / "config.yaml"))
    exp = cfg["configs"][a.config]
    budget = a.budget or cfg["budget"]["actions_per_run"]
    app_name = "fake" if a.fake else a.app
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_id = f"{app_name}_{a.build}_{a.config}_r{a.run}_{stamp}"
    log = RunLog(a.logs, run_id, live=a.live)

    # ---- device + crash monitor --------------------------------------
    if a.fake:
        from pav.fake import FakeMonitor, FakeNotesApp
        bugs = set(filter(None, a.fake_bugs.split(","))) if a.build == "buggy" else set()
        device = FakeNotesApp(bugs)
        monitor = FakeMonitor(device)
    else:
        from pav.device import Device
        from pav.monitor import CrashMonitor
        app = cfg["apps"][a.app]
        device = Device(app["package"], cfg["device"]["serial"], cfg["device"]["settle_seconds"],
                        setup_clicks=app.get("setup_clicks"), grant=app.get("grant"))
        if not a.no_install:
            device.install(str(ROOT / app[f"apk_{a.build}"]))
        monitor = CrashMonitor(app["package"], cfg["device"]["serial"])
    device.reset_app()
    monitor.clear()

    meta = {"run_id": run_id, "config": a.config, "app": app_name, "build": a.build,
            "run": a.run, "budget": budget, "date": stamp, "exp": exp}
    t0 = time.time()

    # ---- C0: Monkey ----------------------------------------------------
    if exp["kind"] == "monkey":
        if a.fake:
            raise SystemExit("Monkey needs a real emulator.")
        from pav.monkey import run_monkey
        res = run_monkey(device, monitor, log, budget, seed=1000 + a.run)
        summary = {**meta, **res, "reports": [], "llm": None,
                   "seconds": round(time.time() - t0, 1)}
    # ---- C2-C4: agent --------------------------------------------------
    else:
        mode = a.llm or cfg["llm"]["mode"]
        llm = LLM(mode, str(ROOT / cfg["llm"]["cache_dir"]), cfg["pricing"],
                  effort=cfg["models"]["effort"], seed=a.run, logger=log,
                  max_retries_invalid_json=cfg["llm"]["max_retries_invalid_json"],
                  key_file=cfg["llm"]["key_file"], base_url=cfg["llm"]["base_url"])
        small = cfg["models"]["small"]
        vmodel = cfg["models"][exp.get("verifier_model", "small")]
        b = cfg["budget"]
        acfg = AgentConfig(small_model=small, verifier_model=vmodel,
                           use_verifier=exp["verifier"], budget=budget,
                           planner_every=b["planner_every"], planner_stall=b["planner_stall"],
                           max_goal_actions=b["max_goal_actions"],
                           verifier_checks=b["verifier_checks"], sample=a.run,
                           verifier_sees_steps=exp.get("verifier_sees_steps", False))
        tools = ToolLayer(device, log)
        agent = PlanActVerifyAgent(acfg, tools, monitor, llm, log)
        try:
            st = agent.run()
        except KeyboardInterrupt:
            st = agent.state
            meta["interrupted"] = True
        summary = {**meta, "llm_mode": mode, "small_model": small, "verifier_model": vmodel,
                   "actions": st.actions, "activities": sorted(st.activities),
                   "crashes": st.crashes, "first_crash_at": st.first_crash_at,
                   "goals": st.goals, "reports": [r.__dict__ for r in tools.reports],
                   "llm": llm.totals, "seconds": round(time.time() - t0, 1)}

    log.write_json("summary.json", summary)
    log.close()
    print(json.dumps({k: summary[k] for k in ("run_id", "actions", "seconds")}
                     | {"activities": len(summary["activities"]),
                        "crashes": len(summary["crashes"]),
                        "reports": len(summary["reports"]),
                        "cost_usd": round((summary["llm"] or {}).get("cost_usd", 0), 4)},
                     indent=2))
    print(f"logs: {log.dir}")
    return summary


if __name__ == "__main__":
    main()
