import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pav.agent import AgentConfig, PlanActVerifyAgent
from pav.fake import FakeMonitor, FakeNotesApp
from pav.llm import LLM
from pav.monitor import parse_crash_buffer
from pav.runlog import RunLog
from pav.screen import parse_hierarchy
from pav.tools import ToolLayer

XML = """<hierarchy>
<node class="android.widget.FrameLayout" package="p" text="" content-desc="" resource-id="" bounds="[0,0][1080,1920]" clickable="false" />
<node class="android.widget.TextView" package="p" text="3 notes" content-desc="" resource-id="p:id/count" bounds="[0,0][1080,100]" clickable="false" />
<node class="android.widget.EditText" package="p" text="" content-desc="" resource-id="p:id/title" bounds="[0,200][1080,300]" clickable="true" />
<node class="android.widget.Button" package="p" text="Save" content-desc="" resource-id="p:id/save" bounds="[0,1800][1080,1900]" clickable="true" enabled="false" />
<node class="android.widget.Button" package="p" text="Hidden" content-desc="" resource-id="" bounds="[0,0][0,0]" clickable="true" />
</hierarchy>"""


def test_screen_filters_and_numbers():
    s = parse_hierarchy(XML, "p", ".Main")
    assert [e.text for e in s.elements] == ["3 notes", "", "Save"]
    assert s.elements[1].editable and s.elements[1].rid == "title"
    assert "disabled" in s.elements[2].render()
    assert s.signature() == parse_hierarchy(XML, "p", ".Main").signature()


def test_invalid_element_is_feedback_not_exception():
    app = FakeNotesApp()
    app.reset_app()
    t = ToolLayer(app)
    t.get_screen()
    r = t.act("click", 99)
    assert not r.ok and "does not exist" in r.message
    r = t.act("type_text", 0, "x")  # the counter is not editable
    assert not r.ok


def test_crash_parser():
    buf = """--------- beginning of crash
FATAL EXCEPTION: main
Process: org.app, PID: 123
java.lang.NullPointerException: boom
\tat org.app.Main.onClick(Main.java:10)
\tat android.view.View.performClick(View.java:1)
"""
    [c] = parse_crash_buffer(buf)
    assert c.package == "org.app" and c.exception.startswith("java.lang.NullPointerException")
    assert c.stack[0] == "org.app.Main.onClick"


def test_fake_data_loss_bug_is_observable():
    app = FakeNotesApp({"data_loss"})
    app.reset_app()
    t = ToolLayer(app)
    t.get_screen(); t.act("click", 1)                 # Add note
    t.get_screen(); t.act("type_text", 0, "A"); t.act("click", 1)   # Save
    t.get_screen(); t.act("click", 1)                 # open note A
    t.get_screen(); t.act("type_text", 0, "B"); t.act("click", 1)   # Save edit
    assert "B" in t.get_screen().render()
    t.act("restart_app")
    assert '"A"' in t.get_screen().render()           # edit was lost


def test_full_loop_with_mock(tmp_path):
    for verifier in (False, True):
        app = FakeNotesApp({"data_loss", "crash_delete"})
        app.reset_app()
        log = RunLog(tmp_path, f"r{verifier}")
        llm = LLM("mock", str(tmp_path / "cache"), {}, logger=log)
        cfg = AgentConfig("m", "m", use_verifier=verifier, budget=40)
        agent = PlanActVerifyAgent(cfg, ToolLayer(app, log), FakeMonitor(app), llm, log)
        st = agent.run()
        assert st.actions == 40 and st.goals
        assert llm.totals["calls"] > 0


def test_hint_is_not_content():
    xml = ('<hierarchy><node class="android.widget.EditText" package="p" text="Insert text here" '
           'hint="Insert text here" content-desc="" resource-id="p:id/t" bounds="[0,0][100,100]" '
           'clickable="true" /></hierarchy>')
    e = parse_hierarchy(xml).elements[0]
    assert e.text == "" and e.hint == "Insert text here"
    assert '"" hint="Insert text here"' in e.render()


def test_row_label_from_checkable_child():
    xml = ('<hierarchy><node class="LinearLayout" package="p" text="" content-desc="" resource-id="" '
           'bounds="[0,0][900,100]" clickable="true">'
           '<node class="android.widget.CheckedTextView" package="p" text="Agenda" content-desc="" '
           'resource-id="" bounds="[10,10][800,90]" clickable="false" checkable="true" /></node></hierarchy>')
    els = parse_hierarchy(xml).elements
    assert len(els) == 1 and els[0].text == "Agenda"


def test_verifier_sees_steps_only_in_c5():
    from pav.agent import TraceStep
    trace = [TraceStep("click", i, "", "r", "ok", True, f"SCREEN{i}") for i in range(1, 4)]
    text = PlanActVerifyAgent._fmt_step_screens(trace)
    # intermediate screens 1 and 2 are shown; the last one is the AFTER screen
    assert "SCREEN1" in text and "SCREEN2" in text and "SCREEN3" not in text
    assert PlanActVerifyAgent._fmt_step_screens(trace[:1]) == ""

    prompts = {}
    for steps in (False, True):
        app = FakeNotesApp({"data_loss"})
        app.reset_app()
        log = RunLog(Path("/tmp") / "pav_test_c5", f"s{steps}")
        llm = LLM("mock", "/tmp/pav_test_c5/cache", {}, logger=log)
        seen = []
        orig = llm.call
        def spy(role, model, system, user, *a, **k):
            if role == "verifier":
                seen.append(user)
            return orig(role, model, system, user, *a, **k)
        llm.call = spy
        cfg = AgentConfig("m", "m", use_verifier=True, budget=40, verifier_sees_steps=steps)
        PlanActVerifyAgent(cfg, ToolLayer(app, log), FakeMonitor(app), llm, log).run()
        prompts[steps] = seen
    assert not any("Intermediate screens" in u for u in prompts[False])
    assert any("Intermediate screens" in u for u in prompts[True])
