"""Per-run logging: one directory per run with events.jsonl and summary.json."""
from __future__ import annotations

import json
import time
from pathlib import Path


class RunLog:
    def __init__(self, root: str | Path, run_id: str, live: bool = False):
        self.dir = Path(root) / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self._events = open(self.dir / "events.jsonl", "a", encoding="utf-8")
        self.t0 = time.time()
        self.live = live

    def event(self, kind: str, **data) -> None:
        rec = {"t": round(time.time() - self.t0, 2), "kind": kind, **data}
        self._events.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        self._events.flush()
        if self.live:
            line = _live_line(kind, data)
            if line:
                if line.startswith("\n"):
                    print()
                print(f"[{rec['t']:6.1f}s] {line.lstrip()}", flush=True)

    def write_json(self, name: str, obj) -> None:
        with open(self.dir / name, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False, default=str)

    def close(self) -> None:
        self._events.close()


def _live_line(kind: str, d: dict) -> str | None:
    """A short human-readable line for demos (--live); None hides the event."""
    if kind == "plan":
        return f"\nPLAN     goal: {d.get('goal', '')}"
    if kind == "action":
        who = "VERIFY " if d.get("by") == "verifier" else "ACT    "
        arg = f" {d['text']!r}" if d.get("text") else ""
        el = f"[{d['element']}]" if d.get("element", -1) >= 0 else ""
        return f"{who}  {d.get('action')}{el}{arg}  -- {d.get('reason', '')[:110]}"
    if kind == "verdict":
        return f"VERDICT  {str(d.get('decision', '')).upper()}: {d.get('reason', '')[:160]}"
    if kind == "bug_report":
        return f">>> BUG REPORT ({d.get('bug_type')}): {d.get('description', '')[:200]}"
    if kind == "crash":
        return f">>> CRASH: {d.get('exception', '')[:160]}"
    if kind == "goal_end":
        return f"         goal ended: {d.get('end')}"
    return None
