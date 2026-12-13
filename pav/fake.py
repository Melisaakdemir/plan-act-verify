"""A tiny simulated notes app with the same interface as Device and CrashMonitor.

Used for tests, for developing prompts without an emulator, and as an offline demo.
Injected bugs (all optional):
  data_loss    - a note saved after an edit is lost when the app restarts
  wrong_count  - the "N notes" counter is off by one when N >= 2
  crash_delete - "Delete all" on an empty list throws a NullPointerException
"""
from __future__ import annotations

from .monitor import Crash
from .screen import Screen, parse_hierarchy

PKG = "org.fake.notes"


def _node(cls, text="", rid="", bounds=(0, 0, 100, 100), clickable=False, desc=""):
    b = "[{},{}][{},{}]".format(*bounds)
    return (f'<node class="android.widget.{cls}" package="{PKG}" text="{text}" '
            f'content-desc="{desc}" resource-id="{PKG}:id/{rid}" bounds="{b}" '
            f'clickable="{str(clickable).lower()}" long-clickable="false" '
            f'scrollable="false" checkable="false" checked="false" enabled="true" />')


class FakeNotesApp:
    def __init__(self, bugs: set[str] | None = None):
        self.bugs = bugs or set()
        self.package = PKG
        self.saved: list[str] = []      # persisted storage
        self.notes: list[str] = []      # in-memory list shown on screen
        self.page = "list"
        self.draft = ""
        self.editing: int | None = None
        self.crashes: list[Crash] = []
        self.running = True

    # ---- Device interface --------------------------------------------
    def reset_app(self):
        self.saved, self.notes = [], []
        self.start_app()

    def start_app(self):
        self.running = True
        self.notes = list(self.saved)
        self.page = "list"

    def restart_app(self):
        self.start_app()

    def current(self):
        return (PKG, ".EditActivity" if self.page == "edit" else ".MainActivity")

    def hide_keyboard(self):
        pass

    def screen(self) -> Screen:
        pkg, act = self.current()
        return parse_hierarchy(self._xml(), package=pkg, activity=act, only_package=PKG)

    def _xml(self) -> str:
        nodes = []
        if self.page == "list":
            n = len(self.notes)
            shown = n + 1 if ("wrong_count" in self.bugs and n >= 2) else n
            nodes.append(_node("TextView", f"{shown} notes", "count", (0, 0, 1080, 100)))
            for i, t in enumerate(self.notes):
                nodes.append(_node("TextView", t, "note", (0, 200 + 100 * i, 1080, 290 + 100 * i), True))
            nodes.append(_node("Button", "Add note", "add", (0, 1800, 540, 1900), True))
            nodes.append(_node("Button", "Delete all", "delete_all", (540, 1800, 1080, 1900), True))
        else:
            nodes.append(_node("EditText", self.draft, "title", (0, 200, 1080, 300), True))
            nodes.append(_node("Button", "Save", "save", (0, 1800, 1080, 1900), True))
        return "<hierarchy>" + "".join(nodes) + "</hierarchy>"

    def _hit(self, x, y):
        for e in self.screen().elements:
            x1, y1, x2, y2 = e.bounds
            if x1 <= x <= x2 and y1 <= y <= y2:
                return e
        return None

    def tap(self, x, y):
        e = self._hit(x, y)
        if not e:
            return
        if e.rid == "add":
            self.page, self.draft, self.editing = "edit", "", None
        elif e.rid == "note":
            self.editing = self.notes.index(e.text)
            self.page, self.draft = "edit", e.text
        elif e.rid == "delete_all":
            if not self.notes and "crash_delete" in self.bugs:
                self.crashes.append(Crash(PKG, "java.lang.NullPointerException: list",
                                          ["org.fake.notes.MainActivity.deleteAll",
                                           "android.view.View.performClick"]))
                self.page = "list"
                return
            self.notes, self.saved = [], []
        elif e.rid == "save":
            if self.draft.strip():
                if self.editing is None:
                    self.notes.append(self.draft)
                    self.saved.append(self.draft)
                else:
                    self.notes[self.editing] = self.draft
                    if "data_loss" not in self.bugs:
                        self.saved[self.editing] = self.draft
            self.page = "list"

    def long_tap(self, x, y):
        self.tap(x, y)

    def type_into(self, x, y, text):
        e = self._hit(x, y)
        if e and e.rid == "title":
            self.draft = text

    def swipe(self, *a):
        pass

    def back(self):
        self.page = "list"


class FakeMonitor:
    def __init__(self, app: FakeNotesApp):
        self.app = app
        self.seen = 0

    def clear(self):
        self.seen = len(self.app.crashes)

    def read_crash_log(self):
        new = self.app.crashes[self.seen:]
        self.seen = len(self.app.crashes)
        return new
