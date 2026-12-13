"""LLM access: one stateless JSON call per decision.

Modes
  real   - call the Claude API; every response is cached on disk by input hash
  replay - read only from the cache; a miss is an error (free, deterministic reruns)
  mock   - no API at all; a role-aware random policy returns valid JSON

Every call is appended to the run's events with token counts and USD cost.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path


@dataclass
class LLMResult:
    data: dict
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read: int = 0
    cache_write: int = 0
    cost_usd: float = 0.0
    cached: bool = False   # served from the local response cache (no API call)


class LLM:
    def __init__(self, mode: str, cache_dir: str, pricing: dict, effort: str = "low",
                 seed: int = 0, logger=None, max_retries_invalid_json: int = 1,
                 key_file: str = "~/.config/pav/anthropic_api_key",
                 base_url: str = "https://api.anthropic.com"):
        self.mode = mode
        self.cache = Path(cache_dir)
        self.cache.mkdir(parents=True, exist_ok=True)
        self.pricing = pricing
        self.effort = effort
        self.log = logger
        self.rng = random.Random(seed)
        self.retries = max_retries_invalid_json
        self.totals = {"calls": 0, "api_calls": 0, "input_tokens": 0, "output_tokens": 0,
                       "cache_read": 0, "cache_write": 0, "cost_usd": 0.0}
        self._client = None
        self.key_file = os.path.expanduser(key_file)
        self.base_url = base_url

    def _make_client(self):
        """API key: ANTHROPIC_API_KEY if set, else the key file outside the repo.
        The base URL is pinned so a stray ANTHROPIC_BASE_URL cannot redirect calls."""
        import anthropic
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key and os.path.exists(self.key_file):
            key = open(self.key_file).read().strip()
        if not key:
            raise RuntimeError(f"No API key: set ANTHROPIC_API_KEY or put the key in "
                               f"{self.key_file} (outside the repository)")
        return anthropic.Anthropic(api_key=key, base_url=self.base_url)

    # ------------------------------------------------------------------
    def call(self, role: str, model: str, system: str, user: str, schema: dict,
             mock_hint: dict | None = None, sample: int = 0) -> LLMResult:
        """sample distinguishes repeated runs so each of the 3 runs is a fresh draw
        while a rerun of the same run replays exactly."""
        key = hashlib.sha256(json.dumps(
            [model, self.effort, system, user, schema, sample], sort_keys=True).encode()
        ).hexdigest()
        path = self.cache / f"{key}.json"

        if self.mode == "mock":
            res = LLMResult(data=self._mock(role, mock_hint or {}), model="mock")
        elif path.exists():
            res = LLMResult(**json.loads(path.read_text()))
            res.cached = True
        elif self.mode == "replay":
            raise RuntimeError(f"replay mode: no cached response for {role} call {key[:10]}")
        else:
            res = self._real(model, system, user, schema)
            path.write_text(json.dumps(res.__dict__))

        self._account(res)
        if self.log:
            self.log.event("llm_call", role=role, model=res.model, cached=res.cached,
                           input_tokens=res.input_tokens, output_tokens=res.output_tokens,
                           cache_read=res.cache_read, cost_usd=round(res.cost_usd, 6),
                           prompt=user, response=res.data)
        return res

    # ------------------------------------------------------------------
    def _real(self, model: str, system: str, user: str, schema: dict) -> LLMResult:
        if self._client is None:
            self._client = self._make_client()
        last_err = None
        for _ in range(self.retries + 1):
            resp = self._client.messages.create(
                model=model,
                max_tokens=4000,
                # stable system prompt first, so it is cached across calls
                system=[{"type": "text", "text": system,
                         "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}],
                output_config={"effort": self.effort,
                               "format": {"type": "json_schema", "schema": schema}},
            )
            if resp.stop_reason == "refusal":
                last_err = f"refusal: {resp.stop_details}"
                continue
            text = next((b.text for b in resp.content if b.type == "text"), "")
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                last_err = f"invalid JSON ({e}); stop_reason={resp.stop_reason}"
                continue
            u = resp.usage
            res = LLMResult(
                data=data, model=model,
                input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                cache_read=getattr(u, "cache_read_input_tokens", 0) or 0,
                cache_write=getattr(u, "cache_creation_input_tokens", 0) or 0,
            )
            res.cost_usd = self._cost(res)
            return res
        raise RuntimeError(f"LLM call failed: {last_err}")

    def _cost(self, r: LLMResult) -> float:
        p = self.pricing.get(r.model)
        if not p:
            return 0.0
        return (r.input_tokens * p["input"] + r.output_tokens * p["output"]
                + r.cache_read * p["cache_read"] + r.cache_write * p["cache_write"]) / 1e6

    def _account(self, r: LLMResult) -> None:
        t = self.totals
        t["calls"] += 1
        # cached responses cost nothing *now*, but the run's cost is what it would
        # cost live, so experiment costs are comparable whether or not they replayed
        t["api_calls"] += 0 if r.cached else 1
        t["input_tokens"] += r.input_tokens
        t["output_tokens"] += r.output_tokens
        t["cache_read"] += r.cache_read
        t["cache_write"] += r.cache_write
        t["cost_usd"] += r.cost_usd

    # ------------------------------------------------------------------
    def _mock(self, role: str, hint: dict) -> dict:
        """Valid-but-dumb responses so the whole loop runs without any API."""
        rng = self.rng
        n = max(hint.get("n_elements", 1), 1)
        if role == "planner":
            return {"reason": "mock", "goal": rng.choice([
                "Create a new item, go back, and check it is still listed",
                "Open the settings screen and change one option",
                "Edit an existing item and check the change is shown",
            ])}
        if role == "executor":
            roll = rng.random()
            if roll < 0.08:
                action = "goal_done"
            elif roll < 0.15:
                action = "back"
            elif roll < 0.25 and hint.get("editable"):
                return {"reason": "mock", "action": "type_text",
                        "element": rng.choice(hint["editable"]), "text": "mock text",
                        "direction": "down", "bug_type": "none", "bug_description": ""}
            else:
                action = "click"
            return {"reason": "mock", "action": action, "element": rng.randrange(n),
                    "text": "", "direction": "down", "bug_type": "none",
                    "bug_description": ""}
        if role == "verifier":
            if hint.get("checks_left", 0) > 0 and rng.random() < 0.3:
                return {"reason": "mock", "decision": "check", "check_action": "back",
                        "element": -1, "text": "", "direction": "down",
                        "bug_type": "none", "evidence": "", "confidence": 0.0}
            bug = rng.random() < 0.15
            return {"reason": "mock", "decision": "bug" if bug else "no_bug",
                    "check_action": "back", "element": -1, "text": "", "direction": "down",
                    "bug_type": "data_loss" if bug else "none",
                    "evidence": "mock evidence" if bug else "", "confidence": 0.5}
        raise ValueError(role)
