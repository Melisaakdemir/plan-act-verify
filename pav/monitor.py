"""Crash monitor: reads the logcat crash buffer after every action. No LLM involved."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .device import adb

_FRAME = re.compile(r"^\s*at\s+([\w.$<>]+)\(")


@dataclass
class Crash:
    package: str
    exception: str
    stack: list[str]

    @property
    def signature(self) -> str:
        """Exception type + top app frames; used to match Themis/injected crashes."""
        top = [f for f in self.stack if not f.startswith(("android.", "java.", "com.android."))][:3]
        return hashlib.sha1((self.exception.split(":")[0] + "|" + "|".join(top)).encode()).hexdigest()[:10]


def parse_crash_buffer(text: str) -> list[Crash]:
    crashes: list[Crash] = []
    cur: Crash | None = None
    want_exc = False
    for line in text.splitlines():
        if "FATAL EXCEPTION" in line:
            cur = Crash(package="", exception="", stack=[])
            crashes.append(cur)
            want_exc = False
            continue
        if cur is None:
            continue
        if line.strip().startswith("Process:"):
            cur.package = line.split("Process:", 1)[1].split(",")[0].strip()
            want_exc = True
            continue
        if want_exc and line.strip():
            cur.exception = line.strip()
            want_exc = False
            continue
        m = _FRAME.match(line)
        if m:
            cur.stack.append(m.group(1))
    return crashes


class CrashMonitor:
    def __init__(self, package: str, serial: str | None = None):
        self.package = package
        self.serial = serial
        self.seen = 0

    def clear(self) -> None:
        adb("logcat", "-b", "crash", "-c", serial=self.serial)
        self.seen = 0

    def read_crash_log(self) -> list[Crash]:
        """Return crashes of the app under test that appeared since the last call."""
        text = adb("logcat", "-b", "crash", "-d", "-v", "raw", serial=self.serial)
        all_crashes = [c for c in parse_crash_buffer(text) if c.package == self.package]
        new = all_crashes[self.seen:]
        self.seen = len(all_crashes)
        return new
