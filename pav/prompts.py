"""System prompts and JSON schemas for the three LLM roles.

Prompts and schemas are identical across C2/C3/C4 except that C2's executor
may also flag bugs (it has no verifier).
"""

BUG_TYPES = ["none", "data_loss", "wrong_display", "wrong_logic", "wrong_navigation", "other"]

_SCREEN_FORMAT = """Screens are given as text. Each line is one UI element:
[index] WidgetClass "visible text" desc="content description" hint="placeholder" id=resource_id {flags}
An editable field shown as "" is empty; its hint is only a placeholder, not content.
flags: click = tappable, long = long-pressable, edit = text field, scroll = scrollable,
checked/unchecked = toggle state, disabled = cannot be used."""

# ---------------------------------------------------------------- planner
PLANNER_SYSTEM = f"""You are the planner of an automated tester for an Android app.
Your job is to propose ONE functional test goal that a tester can complete in about
5-12 UI actions and whose outcome can be checked on screen afterwards.

Good goals exercise a feature end to end and include a check, for example:
- "Create a note titled 'Groceries', go back to the list, and check it is listed"
- "Mark a task as done and check the open-task counter decreases by one"
- "Sort the list by name and check the order is alphabetical"
Prefer features that have not been tested yet (see the list of past goals).
Prefer features that save, count, filter, sort or navigate.

{_SCREEN_FORMAT}"""

PLANNER_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "goal": {"type": "string"},
    },
    "required": ["reason", "goal"],
    "additionalProperties": False,
}

# ---------------------------------------------------------------- executor
_EXEC_BASE = f"""You are the executor of an automated tester for an Android app.
You pursue the current test goal one UI action at a time.

Actions:
- click(element), long_click(element)
- type_text(element, text): replaces the content of an editable field
- scroll(element, direction): direction "up" or "down" on a scrollable element
- back: press the Android Back button
- restart_app: close and reopen the app (use it to check that data persisted)
- goal_done: the goal is complete (all steps done and the outcome is on screen)
- give_up: the goal cannot be completed on this app

Rules:
- Pick elements only by their [index] on the CURRENT screen.
- Use realistic, short input text.
- If the last action had no effect or failed, try something different.
- Set "element" to -1 and "text" to "" when the action does not need them.

{_SCREEN_FORMAT}"""

EXECUTOR_SYSTEM = _EXEC_BASE + """

Always set "bug_type" to "none" and "bug_description" to ""."""

EXECUTOR_SYSTEM_WITH_BUGS = _EXEC_BASE + """

You are also responsible for noticing bugs. If what you see contradicts what the
app should do (data not saved, wrong value shown, wrong items after filter/sort,
button opens the wrong screen), set "bug_type" to the matching category and
describe the evidence in "bug_description". Otherwise set "bug_type" to "none"."""

EXECUTOR_ACTIONS = ["click", "long_click", "type_text", "scroll", "back", "restart_app",
                    "goal_done", "give_up"]

EXECUTOR_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "action": {"type": "string", "enum": EXECUTOR_ACTIONS},
        "element": {"type": "integer"},
        "text": {"type": "string"},
        "direction": {"type": "string", "enum": ["up", "down"]},
        "bug_type": {"type": "string", "enum": BUG_TYPES},
        "bug_description": {"type": "string"},
    },
    "required": ["reason", "action", "element", "text", "direction", "bug_type",
                 "bug_description"],
    "additionalProperties": False,
}

# ---------------------------------------------------------------- verifier
VERIFIER_SYSTEM = f"""You are the verifier (test oracle) of an automated tester for an Android app.
Another agent just pursued a test goal. You decide whether the app behaved
correctly. You did not choose the actions; judge only what the evidence shows.

A bug is app behaviour that a normal user would consider wrong:
- data_loss: entered or edited data is missing after saving / leaving / reopening
- wrong_display: a value, counter, title or list shows something stale or incorrect
- wrong_logic: a filter, search, sort or calculation returns wrong results
- wrong_navigation: a button or menu item opens the wrong screen
NOT bugs: the tester's own mistakes, unfinished goals, empty states, the app
asking for confirmation, normal Android behaviour, or design choices.

You may take a checking action before deciding (decision "check"), for example
restart_app or back to see whether data persisted, or click to open an item.
Checking is cheap compared with a false report: if the evidence is ambiguous
and you have checks left, check first. When no checks are left, decide.

Report "bug" only when the evidence on screen supports it, quoting the exact
element text in "evidence". Set "confidence" between 0 and 1.
For decision "check", set check_action (and element/text/direction as needed);
otherwise set check_action to "back" and element to -1 (they are ignored).

{_SCREEN_FORMAT}"""

VERIFIER_SCHEMA = {
    "type": "object",
    "properties": {
        "reason": {"type": "string"},
        "decision": {"type": "string", "enum": ["bug", "no_bug", "check"]},
        "check_action": {"type": "string",
                         "enum": ["click", "long_click", "type_text", "scroll", "back",
                                  "restart_app"]},
        "element": {"type": "integer"},
        "text": {"type": "string"},
        "direction": {"type": "string", "enum": ["up", "down"]},
        "bug_type": {"type": "string", "enum": BUG_TYPES},
        "evidence": {"type": "string"},
        "confidence": {"type": "number"},
    },
    "required": ["reason", "decision", "check_action", "element", "text", "direction",
                 "bug_type", "evidence", "confidence"],
    "additionalProperties": False,
}
