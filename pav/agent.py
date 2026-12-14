"""Plan, Act, Verify agent.

Outer structure of one run (budget = number of UI actions):

    while actions < budget:
        goal  = planner(screen, past goals)                         # planning
        loop:                                                        # inner loop
            step = executor(goal, screen, trace, feedback)           # ReAct step
            result = tools.act(step); screen = get_screen()          # act + observe
            crashes = monitor.read_crash_log()                       # non-LLM oracle
            stop on goal_done / give_up / stall / re-plan interval
        verdict = verifier(goal, before, after, trace) [+ checks]    # outer loop

Config C2 has no verifier; its executor may flag bugs itself.
Config C5 is C3 plus the screen after every tester action in the verifier's input
(added after the main experiments, to test the missed-bug analysis).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import prompts as P
from .tools import BugReport, ToolLayer


@dataclass
class AgentConfig:
    small_model: str
    verifier_model: str
    use_verifier: bool
    budget: int = 150
    planner_every: int = 10
    planner_stall: int = 3
    loop_warn: int = 3       # warn when the same screen is reached this many times in a goal
    loop_stop: int = 4       # ... and end the goal at this many
    max_goal_actions: int = 15
    verifier_checks: int = 2
    verifier_sees_steps: bool = False  # C5: verifier also gets intermediate screens
    sample: int = 0          # run index: makes LLM cache keys differ between runs


@dataclass
class TraceStep:
    action: str
    element: int
    text: str
    reason: str
    result: str
    screen_changed: bool
    screen_after: str = ""   # rendered screen after this action


@dataclass
class RunState:
    actions: int = 0
    goals: list[dict] = field(default_factory=list)
    activities: set[str] = field(default_factory=set)
    crashes: list[dict] = field(default_factory=list)
    first_crash_at: int | None = None


class PlanActVerifyAgent:
    def __init__(self, cfg: AgentConfig, tools: ToolLayer, monitor, llm, log):
        self.cfg = cfg
        self.tools = tools
        self.monitor = monitor
        self.llm = llm
        self.log = log
        self.state = RunState()

    # ================================================================ run
    def run(self) -> RunState:
        screen = self.tools.get_screen()
        self._seen(screen)
        while self.state.actions < self.cfg.budget:
            goal = self._plan(screen)
            before = screen
            trace, screen, end_reason = self._pursue(goal, screen)
            record = {"goal": goal, "start_action": self.state.actions - len(trace),
                      "n_actions": len(trace), "end": end_reason, "verdict": None}
            if self.cfg.use_verifier and trace and end_reason != "crash":
                record["verdict"], screen = self._verify(goal, before, screen, trace)
            self.state.goals.append(record)
            self.log.event("goal_end", **record)
        return self.state

    # ============================================================ planning
    def _plan(self, screen) -> str:
        past = "\n".join(f"- {g['goal']} ({g['end']})" for g in self.state.goals[-15:]) or "- none"
        user = (f"Past goals:\n{past}\n\nActivities visited so far: "
                f"{', '.join(sorted(self.state.activities)) or 'none'}\n\n"
                f"Current screen:\n{screen.render()}\n\nPropose the next test goal.")
        res = self.llm.call("planner", self.cfg.small_model, P.PLANNER_SYSTEM, user,
                            P.PLANNER_SCHEMA, mock_hint={}, sample=self._sample())
        goal = res.data["goal"].strip()
        self.log.event("plan", goal=goal, reason=res.data.get("reason", ""),
                       at_action=self.state.actions)
        return goal

    # =========================================================== acting
    def _pursue(self, goal: str, screen):
        """Inner loop: executor acts until the goal ends. Returns (trace, screen, why)."""
        trace: list[TraceStep] = []
        feedback = "This is the first action for this goal."
        stall = 0
        visits: dict[str, int] = {screen.signature(): 1}  # loop detection
        system = P.EXECUTOR_SYSTEM if self.cfg.use_verifier else P.EXECUTOR_SYSTEM_WITH_BUGS
        while True:
            if self.state.actions >= self.cfg.budget:
                return trace, screen, "budget"
            if len(trace) >= self.cfg.max_goal_actions:
                return trace, screen, "goal_too_long"
            if trace and len(trace) % self.cfg.planner_every == 0:
                return trace, screen, "replan_interval"
            if stall >= self.cfg.planner_stall:
                return trace, screen, "stalled"
            if visits.get(screen.signature(), 0) >= self.cfg.loop_stop:
                return trace, screen, "looping"

            user = (f"Test goal: {goal}\n\nActions so far for this goal:\n"
                    f"{self._fmt_trace(trace)}\n\nFeedback on the last action: {feedback}\n\n"
                    f"Current screen:\n{screen.render()}\n\nChoose the next action.")
            hint = {"n_elements": len(screen.elements),
                    "editable": [e.idx for e in screen.elements if e.editable]}
            step = self.llm.call("executor", self.cfg.small_model, system, user,
                                 P.EXECUTOR_SCHEMA, mock_hint=hint, sample=self._sample()).data

            # C2 only: the executor flags bugs itself
            if not self.cfg.use_verifier and step.get("bug_type", "none") != "none":
                self.tools.report_bug(BugReport(
                    bug_type=step["bug_type"], description=step.get("bug_description", ""),
                    evidence=step.get("bug_description", ""), confidence=1.0, goal=goal,
                    action_index=self.state.actions, reporter="executor",
                    extra={"activity": screen.activity}))

            if step["action"] in ("goal_done", "give_up"):
                self.log.event("goal_signal", signal=step["action"], reason=step["reason"])
                return trace, screen, step["action"]

            new_screen, result = self._do(step["action"], step["element"], step["text"],
                                          step["direction"])
            changed = new_screen.signature() != screen.signature()
            trace.append(TraceStep(step["action"], step["element"], step["text"],
                                   step["reason"], result.message, changed,
                                   new_screen.render()))
            self.log.event("action", by="executor", n=self.state.actions, goal=goal,
                           action=step["action"], element=step["element"], text=step["text"],
                           reason=step["reason"], ok=result.ok, result=result.message,
                           changed=changed, activity=new_screen.activity)

            # feedback for the next step (inner loop)
            if not result.ok:
                feedback = f"FAILED: {result.message}"
            elif not changed:
                feedback = f"{result.message} The screen did NOT change."
            else:
                feedback = f"{result.message} The screen changed."
            stall = 0 if changed and result.ok else stall + 1
            # Loop detection: an open/close cycle changes the screen every step, so the
            # stall counter misses it; counting visits to the same screen does not.
            sig = new_screen.signature()
            visits[sig] = visits.get(sig, 0) + 1
            if visits[sig] >= self.cfg.loop_warn:
                feedback += (f" WARNING: you have reached this exact screen {visits[sig]} times "
                             f"for this goal; you are going in circles. Choose a different "
                             f"element or action, or give_up if the goal is not possible.")
            screen = new_screen

            if self._check_crash(goal):
                screen = self._recover()
                return trace, screen, "crash"
            screen = self._stay_in_app(screen)

    def _do(self, action, element, text, direction):
        result = self.tools.act(action, element, text, direction)
        self.state.actions += 1
        screen = self.tools.get_screen()
        self._seen(screen)
        return screen, result

    # ========================================================== verifying
    def _verify(self, goal, before, after, trace):
        """Outer loop: verifier judges the goal, optionally taking checking actions."""
        checks_left = self.cfg.verifier_checks
        screen = after
        check_log: list[str] = []
        while True:
            user = (f"Test goal: {goal}\n\nScreen BEFORE the goal:\n{before.render()}\n\n"
                    f"Actions taken by the tester:\n{self._fmt_trace(trace)}\n\n"
                    + (self._fmt_step_screens(trace) if self.cfg.verifier_sees_steps else "")
                    + 
                    f"Screen AFTER the goal:\n{after.render()}\n\n"
                    + (f"Your checking actions so far:\n" + "\n".join(check_log) +
                       f"\n\nCurrent screen after your checks:\n{screen.render()}\n\n"
                       if check_log else "")
                    + f"Checking actions left: {checks_left}. Decide.")
            v = self.llm.call("verifier", self.cfg.verifier_model, P.VERIFIER_SYSTEM, user,
                              P.VERIFIER_SCHEMA, mock_hint={"checks_left": checks_left,
                                                            "n_elements": len(screen.elements)},
                              sample=self._sample()).data
            decision = v["decision"]
            if decision == "check" and checks_left > 0 and self.state.actions < self.cfg.budget:
                checks_left -= 1
                new_screen, result = self._do(v["check_action"], v["element"], v["text"],
                                              v["direction"])
                changed = new_screen.signature() != screen.signature()
                check_log.append(f"- {v['check_action']}({v['element']}) -> {result.message}"
                                 f"{'' if changed else ' (screen unchanged)'}")
                self.log.event("action", by="verifier", n=self.state.actions, goal=goal,
                               action=v["check_action"], element=v["element"], text=v["text"],
                               reason=v["reason"], ok=result.ok, result=result.message,
                               changed=changed, activity=new_screen.activity)
                screen = new_screen
                if self._check_crash(goal):
                    return {"decision": "crash"}, self._recover()
                screen = self._stay_in_app(screen)
                continue
            if decision == "check":  # no checks or budget left: treat as no verdict
                decision = "no_bug"
            if decision == "bug":
                self.tools.report_bug(BugReport(
                    bug_type=v["bug_type"], description=v["reason"], evidence=v["evidence"],
                    confidence=float(v["confidence"]), goal=goal,
                    action_index=self.state.actions, reporter="verifier",
                    extra={"activity": screen.activity, "checks_used":
                           self.cfg.verifier_checks - checks_left}))
            verdict = {"decision": decision, "bug_type": v["bug_type"],
                       "confidence": v["confidence"], "reason": v["reason"],
                       "checks_used": self.cfg.verifier_checks - checks_left}
            self.log.event("verdict", goal=goal, **verdict)
            return verdict, screen

    # ============================================================ helpers
    def _check_crash(self, goal) -> bool:
        crashes = self.monitor.read_crash_log()
        for c in crashes:
            rec = {"at_action": self.state.actions, "goal": goal, "exception": c.exception,
                   "signature": c.signature, "stack": c.stack[:15]}
            self.state.crashes.append(rec)
            if self.state.first_crash_at is None:
                self.state.first_crash_at = self.state.actions
            self.log.event("crash", **rec)
        return bool(crashes)

    def _recover(self):
        self.tools.device.restart_app()
        screen = self.tools.get_screen()
        self._seen(screen)
        return screen

    def _stay_in_app(self, screen):
        """If an action left the app (e.g. Back on the root screen), relaunch it."""
        if screen.package and screen.package != self.tools.device.package:
            self.log.event("left_app", package=screen.package)
            self.tools.device.start_app()
            screen = self.tools.get_screen()
            self._seen(screen)
        return screen

    def _seen(self, screen):
        if screen.package == self.tools.device.package and screen.activity:
            self.state.activities.add(screen.activity)

    def _sample(self) -> int:
        return self.cfg.sample

    @staticmethod
    def _fmt_step_screens(trace: list[TraceStep]) -> str:
        """C5: the screen after each tester action except the last (that is AFTER)."""
        steps = list(enumerate(trace, 1))[-12:][:-1]
        if not steps:
            return ""
        first = len(trace) - min(len(trace), 12)  # numbering matches _fmt_trace
        parts = [f"Screen after action {i - first}:\n{s.screen_after}"
                 for i, s in steps if s.screen_after]
        return ("Intermediate screens (after each tester action):\n\n"
                + "\n\n".join(parts) + "\n\n") if parts else ""

    @staticmethod
    def _fmt_trace(trace: list[TraceStep]) -> str:
        if not trace:
            return "- none yet"
        lines = []
        for i, s in enumerate(trace[-12:], 1):
            arg = f"[{s.element}]" if s.element >= 0 else ""
            txt = f' "{s.text}"' if s.text else ""
            lines.append(f"{i}. {s.action}{arg}{txt} -> {s.result}"
                         f"{'' if s.screen_changed else ' (screen unchanged)'}")
        return "\n".join(lines)
