"""Turn a uiautomator accessibility dump into a short, numbered text screen.

Only interactive or text-bearing elements are kept, so prompts stay small.
This module is pure (no device access) and is unit-tested on saved XML.
"""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

_BOUNDS = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")


@dataclass
class Element:
    idx: int
    cls: str
    text: str
    desc: str
    rid: str
    bounds: tuple[int, int, int, int]
    clickable: bool
    long_clickable: bool
    editable: bool
    scrollable: bool
    checkable: bool
    checked: bool
    enabled: bool
    hint: str = ""

    @property
    def center(self) -> tuple[int, int]:
        x1, y1, x2, y2 = self.bounds
        return (x1 + x2) // 2, (y1 + y2) // 2

    def render(self) -> str:
        parts = [f"[{self.idx}] {self.cls}"]
        if self.text:
            parts.append(f'"{_clip(self.text)}"')
        elif self.editable:
            parts.append('""')  # an empty field: say so explicitly
        if self.hint:
            parts.append(f'hint="{_clip(self.hint)}"')
        if self.desc and self.desc != self.text:
            parts.append(f'desc="{_clip(self.desc)}"')
        if self.rid:
            parts.append(f"id={self.rid}")
        flags = []
        if self.clickable:
            flags.append("click")
        if self.long_clickable:
            flags.append("long")
        if self.editable:
            flags.append("edit")
        if self.scrollable:
            flags.append("scroll")
        if self.checkable:
            flags.append("checked" if self.checked else "unchecked")
        if not self.enabled:
            flags.append("disabled")
        if flags:
            parts.append("{" + ",".join(flags) + "}")
        return " ".join(parts)


@dataclass
class Screen:
    package: str
    activity: str
    elements: list[Element] = field(default_factory=list)

    def render(self) -> str:
        head = f"Activity: {self.activity} (package {self.package})"
        if not self.elements:
            return head + "\n(no interactive or text elements)"
        return head + "\n" + "\n".join(e.render() for e in self.elements)

    def signature(self) -> str:
        """Hash of what the agent sees; equal signatures = 'screen unchanged'."""
        return hashlib.sha1(self.render().encode()).hexdigest()[:12]

    def get(self, idx: int) -> Element | None:
        if 0 <= idx < len(self.elements):
            return self.elements[idx]
        return None


def _clip(s: str, n: int = 80) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _short_class(cls: str) -> str:
    return cls.rsplit(".", 1)[-1] if cls else "View"


def _short_rid(rid: str) -> str:
    return rid.split(":id/", 1)[-1] if rid else ""


def _bool(node: ET.Element, name: str) -> bool:
    return node.get(name) == "true"


def _is_interactive(n: ET.Element) -> bool:
    c = n.get("class", "")
    return any(_bool(n, a) for a in ("clickable", "long-clickable", "scrollable", "checkable")) \
        or "EditText" in c


def _child_texts(node: ET.Element, consumed: set[int], limit: int = 3) -> list[str]:
    """Texts of non-interactive descendants (not crossing into interactive ones)."""
    out: list[str] = []

    def walk(n: ET.Element) -> None:
        for ch in n.findall("node"):
            # A non-clickable checkable child (e.g. a menu item's CheckedTextView)
            # is part of the row; a clickable one (a switch) stays its own element.
            label_only = _bool(ch, "checkable") and not _bool(ch, "clickable")
            if _is_interactive(ch) and not label_only:
                continue
            t = (ch.get("text") or ch.get("content-desc") or "").strip()
            if t:
                if len(out) < limit:
                    out.append(t)
                consumed.add(id(ch))
            walk(ch)

    walk(node)
    return out


def parse_hierarchy(xml: str, package: str = "", activity: str = "",
                    only_package: str | None = None) -> Screen:
    """Parse a uiautomator XML dump into a filtered, numbered Screen.

    only_package: drop nodes from other packages (system UI, keyboard).
    """
    root = ET.fromstring(xml)
    elements: list[Element] = []
    seen: set[tuple] = set()
    consumed: set[int] = set()   # text nodes merged into a clickable parent's label
    for node in root.iter("node"):
        if id(node) in consumed:
            continue
        if only_package and node.get("package") not in (only_package, None):
            continue
        m = _BOUNDS.match(node.get("bounds", ""))
        if not m:
            continue
        bounds = tuple(int(v) for v in m.groups())
        if bounds[2] - bounds[0] <= 1 or bounds[3] - bounds[1] <= 1:
            continue  # invisible
        if node.get("visible-to-user") == "false":
            continue
        cls = node.get("class", "")
        text = node.get("text", "") or ""
        desc = node.get("content-desc", "") or ""
        hint = (node.get("hint", "") or "").strip()
        if hint and text.strip() == hint:
            text = ""  # Android reports the placeholder as text when a field is empty
        clickable = _bool(node, "clickable")
        long_clickable = _bool(node, "long-clickable")
        scrollable = _bool(node, "scrollable")
        checkable = _bool(node, "checkable")
        editable = "EditText" in cls or "AutoCompleteTextView" in cls
        interactive = clickable or long_clickable or scrollable or checkable or editable
        if not interactive and not text.strip() and not desc.strip():
            continue
        # A clickable row usually has no text itself; its label is in its children.
        # Pull the children's text up so the model knows what the row is.
        if (clickable or long_clickable) and not editable and not scrollable \
                and not text.strip() and not desc.strip():
            label = _child_texts(node, consumed)
            if label:
                text = " | ".join(label)
        key = (bounds, text, desc, cls)
        if key in seen:
            continue
        seen.add(key)
        elements.append(Element(
            idx=len(elements), cls=_short_class(cls), text=text.strip(),
            desc=desc.strip(), rid=_short_rid(node.get("resource-id", "")),
            bounds=bounds, clickable=clickable, long_clickable=long_clickable,
            editable=editable, scrollable=scrollable, checkable=checkable,
            checked=_bool(node, "checked"), enabled=node.get("enabled") != "false",
            hint=hint if editable else "",
        ))
    return Screen(package=package, activity=activity, elements=elements)
