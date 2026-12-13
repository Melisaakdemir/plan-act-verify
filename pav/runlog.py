"""Per-run logging: one directory per run with events.jsonl and summary.json."""
from __future__ import annotations

import json
import time
from pathlib import Path


class RunLog:
    def __init__(self, root: str | Path, run_id: str):
        self.dir = Path(root) / run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.run_id = run_id
        self._events = open(self.dir / "events.jsonl", "a", encoding="utf-8")
        self.t0 = time.time()

    def event(self, kind: str, **data) -> None:
        rec = {"t": round(time.time() - self.t0, 2), "kind": kind, **data}
        self._events.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        self._events.flush()

    def write_json(self, name: str, obj) -> None:
        with open(self.dir / name, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=2, ensure_ascii=False, default=str)

    def close(self) -> None:
        self._events.close()
