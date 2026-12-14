"""Turn run logs into the paper's tables and figures. No number is typed by hand.

  python analysis/analyze.py labels   # (re)build analysis/labels.csv; fill `matched_bug`
  python analysis/analyze.py score    # tables + figures into analysis/out/

Labeling: for each bug report write the injected bug id it matches (e.g. N3),
or FP if it matches none. Rows already labeled are kept when you rebuild.
Crash bugs are matched automatically: a crash triggers bug X if any stack frame
contains X's `crash_frame` from bugs/injected.csv.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "logs" / "runs"
LABELS = ROOT / "analysis" / "labels.csv"
BUGS = ROOT / "bugs" / "injected.csv"
OUT = ROOT / "analysis" / "out"

# fixed categorical order: color follows the configuration, never its rank
CONFIG_COLORS = {"C0": "#257de0", "C1": "#f47230", "C2": "#00b894", "C3": "#f2a600",
                 "C4": "#ee7fac", "C5": "#7b61ff"}
CONFIG_NAMES = {"C0": "Monkey", "C1": "DroidBot", "C2": "No verifier",
                "C3": "Full (small)", "C4": "Full (large)",
                "C5": "Full (small) + steps"}


# label placement in the cost-F1 scatter (points of C2, C3, C5 lie close together)
LABEL_OFFSETS = {"C2": (6, 12, "left"), "C3": (6, -9, "left"), "C4": (0, -11, "center"),
                 "C5": (8, 2, "left")}


def load_runs(root: Path | None = None) -> list[dict]:
    runs = []
    for p in sorted((root or RUNS).glob("*/summary.json")):
        s = json.loads(p.read_text())
        if s.get("app") == "fake" or s.get("interrupted"):
            continue
        runs.append(s)
    return runs


# ------------------------------------------------------------------ labels
def build_labels() -> None:
    rows = []
    for s in load_runs():
        for i, r in enumerate(s["reports"]):
            rows.append({"run_id": s["run_id"], "config": s["config"], "app": s["app"],
                         "build": s["build"], "report_idx": i, "reporter": r["reporter"],
                         "bug_type": r["bug_type"], "goal": r["goal"],
                         "description": r["description"], "evidence": r["evidence"],
                         "matched_bug": ""})
    new = pd.DataFrame(rows, columns=["run_id", "config", "app", "build", "report_idx",
                                      "reporter", "bug_type", "goal", "description",
                                      "evidence", "matched_bug"])
    if LABELS.exists() and LABELS.stat().st_size and len(new):
        old = pd.read_csv(LABELS, dtype=str).fillna("")
        keep = old.set_index(["run_id", "report_idx"])["matched_bug"]
        new["matched_bug"] = [keep.get((r, str(i)), "") for r, i in
                              zip(new.run_id, new.report_idx)]
    LABELS.parent.mkdir(exist_ok=True)
    new.to_csv(LABELS, index=False)
    todo = (new["matched_bug"] == "").sum() if len(new) else 0
    print(f"{len(new)} reports in {LABELS}; {todo} still unlabeled")


# ------------------------------------------------------------------- score
def score() -> None:
    runs = load_runs()
    if not runs:
        sys.exit("no runs in logs/runs")
    bugs = pd.read_csv(BUGS, dtype=str).fillna("")
    labels = pd.read_csv(LABELS, dtype=str).fillna("") if LABELS.exists() else pd.DataFrame(
        columns=["run_id", "report_idx", "matched_bug"])
    OUT.mkdir(parents=True, exist_ok=True)

    per_run, per_bug = [], []
    for s in runs:
        app_bugs = bugs[bugs.app == s["app"]]
        nc = app_bugs[app_bugs.type != "crash"]
        cr = app_bugs[app_bugs.type == "crash"]
        lab = labels[labels.run_id == s["run_id"]]
        n_reports = len(s["reports"])
        unlabeled = (lab.matched_bug == "").sum() + max(n_reports - len(lab), 0)
        matched = lab[(lab.matched_bug != "") & (lab.matched_bug != "FP")]
        correct_reports = len(matched)
        found_nc = set(matched.matched_bug) & set(nc.bug_id)
        # crash oracle
        found_cr = set()
        for c in s["crashes"]:
            for _, b in cr.iterrows():
                if b.crash_frame and any(b.crash_frame in f for f in c["stack"]):
                    found_cr.add(b.bug_id)
        cost = (s.get("llm") or {}).get("cost_usd", 0.0)
        row = {"run_id": s["run_id"], "config": s["config"], "app": s["app"],
               "build": s["build"], "run": s["run"], "actions": s["actions"],
               "activities": len(s["activities"]), "crash_bugs": len(found_cr),
               "first_crash_at": s.get("first_crash_at"), "reports": n_reports,
               "unlabeled": unlabeled, "cost_usd": cost}
        if s["build"] == "buggy":
            p = correct_reports / n_reports if n_reports else float("nan")
            r = len(found_nc) / len(nc) if len(nc) else float("nan")
            row.update(precision=p, recall=r,
                       f1=(2 * p * r / (p + r)) if n_reports and (p + r) else 0.0,
                       tp_bugs=len(found_nc),
                       cost_per_tp=cost / len(found_nc) if found_nc else float("nan"))
            for _, b in app_bugs.iterrows():
                per_bug.append({"bug_id": b.bug_id, "app": s["app"], "type": b.type,
                                "config": s["config"], "run": s["run"],
                                "found": int(b.bug_id in found_nc | found_cr)})
        else:
            row["false_reports_per_100"] = 100 * n_reports / max(s["actions"], 1)
        per_run.append(row)

    df = pd.DataFrame(per_run)
    df.to_csv(OUT / "per_run.csv", index=False)
    if df.unlabeled.sum():
        print(f"WARNING: {int(df.unlabeled.sum())} reports unlabeled - run `labels` and fill them")

    metrics = [m for m in ("precision", "recall", "f1", "cost_usd", "cost_per_tp",
                           "crash_bugs", "first_crash_at", "activities",
                           "false_reports_per_100") if m in df]
    agg = df.groupby(["config", "build"])[metrics].agg(["mean", "std"]).round(3)
    agg.to_csv(OUT / "summary_by_config.csv")
    (OUT / "summary_by_config.md").write_text(agg.to_markdown())
    print(agg.to_string())

    if per_bug:
        pb = pd.DataFrame(per_bug).groupby(["bug_id", "type", "config"]).found.sum() \
            .unstack("config").fillna(0).astype(int)
        pb.to_csv(OUT / "per_bug.csv")
        (OUT / "per_bug.md").write_text("Runs (of 3) in which each bug was detected\n\n"
                                        + pb.to_markdown())
    _figures(df)
    print(f"tables and figures in {OUT}")


def _figures(df: pd.DataFrame) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 8, "font.family": "serif", "axes.spines.top": False,
                         "axes.spines.right": False, "axes.edgecolor": "#666666",
                         "axes.labelcolor": "#191919", "xtick.color": "#666666",
                         "ytick.color": "#666666"})
    buggy = df[df.build == "buggy"]

    # Fig: F1 per configuration (mean, error bar = SD over runs)
    agents = buggy[buggy.config.isin(["C2", "C3", "C4", "C5"])]
    if len(agents):
        g = agents.groupby("config").f1.agg(["mean", "std"]).reindex(["C2", "C3", "C4", "C5"]).dropna(how="all")
        fig, ax = plt.subplots(figsize=(3.4, 2.4))
        ax.bar([f"{c}\n{CONFIG_NAMES[c]}".replace(" + ", "\n+ ") for c in g.index], g["mean"], yerr=g["std"].fillna(0),
               color=[CONFIG_COLORS[c] for c in g.index], width=0.55, capsize=3,
               edgecolor="white", linewidth=2, error_kw={"elinewidth": 1, "ecolor": "#191919"})
        for i, (v, sd) in enumerate(zip(g["mean"], g["std"].fillna(0))):
            ax.text(i, v + sd + 0.03, f"{v:.2f}", ha="center", va="bottom", color="#191919")
        ax.set_ylabel("F1 (non-crash bugs)")
        ax.set_ylim(0, 1.05)
        ax.grid(axis="y", color="#e6e6e6", linewidth=0.6)
        ax.set_axisbelow(True)
        fig.tight_layout()
        fig.savefig(OUT / "fig_f1.pdf")
        fig.savefig(OUT / "fig_f1.png", dpi=200)
        plt.close(fig)

        # Fig: cost-accuracy, one point per configuration, direct labels
        c = agents.groupby("config").agg(cost=("cost_usd", "mean"), f1=("f1", "mean"))
        fig, ax = plt.subplots(figsize=(3.4, 2.4))
        for cfg, r in c.iterrows():
            ax.scatter(r.cost, r.f1, s=60, color=CONFIG_COLORS[cfg], edgecolor="white",
                       linewidth=1.5, zorder=3)
            dx, dy, ha = LABEL_OFFSETS.get(cfg, (6, 4, "left"))
            ax.annotate(f"{cfg} {CONFIG_NAMES[cfg]}", (r.cost, r.f1), xytext=(dx, dy),
                        textcoords="offset points", color="#191919", ha=ha, va="center")
        ax.set_xlabel("Mean cost per run (USD)")
        ax.set_ylabel("Mean F1")
        ax.set_ylim(0, 0.5)
        ax.set_xlim(0, max(c.cost.max() * 1.5, 0.01))
        ax.grid(color="#e6e6e6", linewidth=0.6)
        ax.set_axisbelow(True)
        fig.tight_layout()
        fig.savefig(OUT / "fig_cost_f1.pdf")
        fig.savefig(OUT / "fig_cost_f1.png", dpi=200)
        plt.close(fig)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "score"
    {"labels": build_labels, "score": score}[cmd]()
