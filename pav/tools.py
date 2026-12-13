"""The agent's tools. Every action goes through here, is validated, and logged.

Invalid calls never raise: they return ToolResult(ok=False, message=...), and that
message is fed back to the executor (part of the inner feedback loop).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .screen import Screen

ACTIONS = ("click", "long_click", "type_text", "scroll", "back", "restart_app")
NEEDS_ELEMENT = {"click", "long_click", "type_text", "scroll"}


@dataclass
class ToolResult:
    ok: bool
    message: str


@dataclass
class BugReport:
    bug_type: str
    description: str
    evidence: str
    confidence: float
    goal: str
    action_index: int
    reporter: str  # "verifier" | "executor" | "crash_monitor"
    extra: dict[str, Any] = field(default_factory=dict)


class ToolLayer:
    def __init__(self, device, logger=None):
        self.device = device
        self.log = logger
        self.screen: Screen | None = None
        self.reports: list[BugReport] = []

    # --- get_screen ----------------------------------------------------
    def get_screen(self) -> Screen:
        self.screen = self.device.screen()
        return self.screen

    # --- actions -------------------------------------------------------
    def act(self, action: str, element: int = -1, text: str = "",
            direction: str = "down") -> ToolResult:
        if action not in ACTIONS:
            return ToolResult(False, f"Unknown action '{action}'. Use one of {ACTIONS}.")
        el = None
        element = element if isinstance(element, int) else -1
        if action in NEEDS_ELEMENT:
            if self.screen is None:
                return ToolResult(False, "No screen read yet.")
            el = self.screen.get(element)
            if el is None:
                return ToolResult(False, f"Element [{element}] does not exist; valid "
                                         f"indices are 0..{len(self.screen.elements) - 1}.")
            if not el.enabled:
                return ToolResult(False, f"Element [{element}] is disabled.")
        try:
            if action == "click":
                self.device.tap(*el.center)
            elif action == "long_click":
                self.device.long_tap(*el.center)
            elif action == "type_text":
                if not el.editable:
                    return ToolResult(False, f"Element [{element}] is not an editable field.")
                self.device.type_into(*el.center, text)
                self.device.hide_keyboard()
            elif action == "scroll":
                x1, y1, x2, y2 = el.bounds
                cx = (x1 + x2) // 2
                top, bot = y1 + (y2 - y1) // 5, y2 - (y2 - y1) // 5
                if direction == "up":
                    self.device.swipe(cx, top, cx, bot)
                else:
                    self.device.swipe(cx, bot, cx, top)
            elif action == "back":
                self.device.back()
            elif action == "restart_app":
                self.device.restart_app()
        except Exception as e:  # device hiccup: report, don't crash the run
            return ToolResult(False, f"Action failed on device: {e}")
        target = f" [{element}] {el.cls} '{el.text or el.desc}'" if el else ""
        return ToolResult(True, f"{action}{target} done.")

    # --- report_bug ----------------------------------------------------
    def report_bug(self, report: BugReport) -> ToolResult:
        self.reports.append(report)
        if self.log:
            self.log.event("bug_report", **report.__dict__)
        return ToolResult(True, f"Bug #{len(self.reports)} recorded.")
