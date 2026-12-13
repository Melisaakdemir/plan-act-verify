"""Scripted reproduction of each injected bug on a running emulator.

Used to check that every bug is reachable and observable on screen before the
experiments, and to demonstrate a bug live:

    python bugs/reproduce.py notes N1        # one bug
    python bugs/reproduce.py notes all       # every bug of an app

Run it once with the buggy and once with the clean APK installed; the printed
observation should differ. Steps use the same tool layer as the agent.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from pav.device import Device  # noqa: E402
from pav.monitor import CrashMonitor  # noqa: E402
from pav.tools import ToolLayer  # noqa: E402


class Driver:
    def __init__(self, app: str):
        cfg = yaml.safe_load(open(ROOT / "config.yaml"))["apps"][app]
        self.dev = Device(cfg["package"], setup_clicks=cfg.get("setup_clicks"),
                          grant=cfg.get("grant"))
        self.t = ToolLayer(self.dev)
        self.mon = CrashMonitor(cfg["package"])

    def fresh(self):
        self.dev.reset_app()
        self.mon.clear()
        return self.screen()

    def screen(self):
        return self.t.get_screen()

    def find(self, text=None, desc=None, rid=None, contains=False):
        for e in self.screen().elements:
            if text is not None and (text in e.text if contains else e.text == text):
                return e.idx
            if desc is not None and e.desc == desc:
                return e.idx
            if rid is not None and e.rid == rid:
                return e.idx
        raise LookupError(f"not on screen: text={text} desc={desc} rid={rid}\n"
                          + self.t.screen.render())

    def click(self, **kw):
        r = self.t.act("click", self.find(**kw))
        assert r.ok, r.message

    def long_click(self, **kw):
        r = self.t.act("long_click", self.find(**kw))
        assert r.ok, r.message

    def type(self, value, **kw):
        r = self.t.act("type_text", self.find(**kw), value)
        assert r.ok, r.message

    def back(self):
        self.t.act("back")

    def restart(self):
        self.t.act("restart_app")

    def texts(self):
        # row labels look like "Eggs | Move": keep the first part
        return [e.text.split(" | ")[0] for e in self.screen().elements if e.text]

    def type_first_field(self, value):
        idx = next(e.idx for e in self.screen().elements if e.editable)
        r = self.t.act("type_text", idx, value)
        assert r.ok, r.message

    def crashed(self):
        return [c.exception for c in self.mon.read_crash_log()]


# ------------------------------------------------------------- Fossify Notes
def notes_new(d: Driver, label: str, checklist: bool):
    d.click(desc="Create a new note")
    d.type(label, rid="locked_note_title")
    d.click(text="Checklist" if checklist else "Text note")
    d.click(text="OK")


def notes_add_items(d: Driver, *items: str):
    for it in items:
        d.click(rid="checklist_fab")
        d.type(it, rid="title_edit_text")
        d.click(text="OK")


def _has(d: Driver, **kw) -> bool:
    try:
        d.find(**kw)
        return True
    except LookupError:
        return False


def N1(d):
    d.fresh(); notes_new(d, "List", True); notes_add_items(d, "Eggs")
    d.long_click(text="Eggs", contains=True)
    d.click(desc="Rename")
    d.type_first_field("Milk")
    d.click(text="OK")
    shown = "Milk" in d.texts()
    d.restart()
    return f"after edit shown={shown}; after restart items={[t for t in d.texts() if t in ('Eggs', 'Milk')]}"


def N2(d):
    d.fresh(); notes_new(d, "List", True); notes_add_items(d, "Eggs", "Milk")
    d.click(text="Eggs", contains=True)       # check Eggs
    d.click(desc="More options")
    d.click(text="Delete checked items")
    return f"items after removing done: {[t for t in d.texts() if t in ('Eggs', 'Milk')]}"


def N3(d):
    d.fresh(); notes_new(d, "List", True); notes_add_items(d, "Eggs", "Milk")
    d.click(text="Eggs", contains=True)
    return f"header: {[t for t in d.texts() if 'checked' in t]}"


def N4(d):
    d.fresh(); notes_new(d, "List", True); notes_add_items(d, "Banana", "Apple", "Cherry")
    d.click(desc="More options")
    d.click(text="Sort by")
    d.click(text="Title")
    d.click(text="Ascending")
    d.click(text="OK")
    return f"order: {[t for t in d.texts() if t in ('Apple', 'Banana', 'Cherry')]}"


def N5(d):
    d.fresh(); notes_new(d, "Plain", False)
    s = d.screen()
    kinds = {e.rid for e in s.elements}
    return f"text editor={'text_note_view' in kinds} checklist={'checklist_fab' in kinds}"


def NC(d):
    d.fresh(); notes_new(d, "List", True); notes_add_items(d, "Eggs")
    d.long_click(text="Eggs", contains=True)
    d.click(desc="Delete")
    return f"crashes: {d.crashed()}"


# ------------------------------------------------------------------- Orgzly
BOOK = "Getting Started with Orgzly"


def org_fresh(d: Driver):
    d.fresh()
    if _has(d, text="Agenda"):            # first launch opens the drawer
        d.back()


def org_open_book(d: Driver):
    org_fresh(d)
    d.click(text=BOOK, contains=True)


def O1(d):
    org_open_book(d)
    d.click(text="Click and hold the note to select it", contains=True)
    if not _has(d, rid="content_view"):   # the section remembers if it was folded
        d.click(rid="content_header")
    d.click(rid="content_view")
    d.type("Edited body", rid="content_edit")
    d.click(desc="Done")
    d.click(text="Click and hold the note to select it", contains=True)
    if not _has(d, rid="content_view"):
        d.click(rid="content_header")
    body = [e.text for e in d.screen().elements if e.rid in ("content_view", "content_edit")]
    return f"content after save: {body}"


def O2(d):
    org_fresh(d)
    d.click(desc="Search")
    d.type("i.todo", rid="search_src_text")
    d.dev.d.press("enter")
    hits = [t for t in d.texts() if t.startswith(("TODO", "DONE"))]
    return f"'i.todo' results: {hits}"


def O3(d):
    org_open_book(d)
    d.long_click(text="Note can have a state", contains=True)
    d.click(rid="toggle_state")
    return f"state rows: {[t[:30] for t in d.texts() if 'Note can have a state' in t]}"


def O4(d):
    org_open_book(d)
    d.click(rid="fab")
    d.type("Buy milk", rid="title_edit")
    d.click(desc="Done")
    d.back()
    return f"card: {[e.text for e in d.screen().elements if BOOK in e.text]}"


def O5(d):
    d.fresh()                              # drawer is open on first launch
    d.click(text="To Do")
    return f"title/query after 'To Do': {[t for t in d.texts()[:3]]}"


def OC(d):
    org_fresh(d)
    d.long_click(text=BOOK, contains=True)
    d.click(desc="More options")
    d.click(text="Rename")
    d.type("X", rid="name")
    d.click(rid="button1")
    return f"crashes: {d.crashed()}; texts: {d.texts()[:4]}"


BUGS = {"notes": {"N1": N1, "N2": N2, "N3": N3, "N4": N4, "N5": N5, "NC": NC},
        "orgzly": {"O1": O1, "O2": O2, "O3": O3, "O4": O4, "O5": O5, "OC": OC}}


if __name__ == "__main__":
    app, which = sys.argv[1], sys.argv[2]
    d = Driver(app)
    for bid, fn in BUGS[app].items():
        if which in ("all", bid):
            try:
                print(f"{bid}: {fn(d)}")
            except Exception as e:  # keep going so one broken script does not hide others
                print(f"{bid}: SCRIPT ERROR {type(e).__name__}: {str(e)[:400]}")
