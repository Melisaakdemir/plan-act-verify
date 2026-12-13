"""Thin wrapper over uiautomator2 + adb: the only module that touches the emulator."""
from __future__ import annotations

import os
import shutil
import subprocess
import time

from .screen import Screen, parse_hierarchy


def adb_path() -> str:
    """Find adb: PATH first, then the default Android Studio SDK location."""
    found = shutil.which("adb")
    if found:
        return found
    for root in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"),
                 os.path.expanduser("~/Library/Android/sdk")):
        if root:
            cand = os.path.join(root, "platform-tools", "adb")
            if os.path.exists(cand):
                return cand
    raise FileNotFoundError("adb not found: install Android Studio's platform-tools "
                            "or set ANDROID_HOME")


def adb(*args: str, serial: str | None = None, timeout: float = 60) -> str:
    cmd = [adb_path()] + (["-s", serial] if serial else []) + list(args)
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return out.stdout


class Device:
    def __init__(self, package: str, serial: str | None = None, settle: float = 0.8,
                 setup_clicks: list[str] | None = None,
                 grant: list[str] | None = None):
        import uiautomator2 as u2  # imported lazily so unit tests need no device
        os.environ.setdefault("ADBUTILS_ADB_PATH", adb_path())
        self.d = u2.connect(serial)
        self.serial = serial
        self.package = package
        self.settle = settle
        self.setup_clicks = setup_clicks or []   # first-run dialogs to dismiss
        self.grant = grant or []                 # runtime permissions to pre-grant
        self.use_invisible_keyboard()

    # --- app lifecycle -------------------------------------------------
    def install(self, apk: str) -> None:
        adb("install", "-r", "-g", apk, serial=self.serial, timeout=180)

    def reset_app(self) -> None:
        """Fresh state for a run: clear data, pre-grant permissions, launch, and
        dismiss first-run dialogs. Identical for every configuration, Monkey included."""
        self.d.app_clear(self.package)
        for perm in self.grant:
            adb("shell", "pm", "grant", self.package, perm, serial=self.serial)
        self.start_app()
        for text in self.setup_clicks:
            el = self.d(text=text)
            if el.wait(timeout=5):
                el.click()
                time.sleep(self.settle)

    def start_app(self) -> None:
        self.d.app_start(self.package, stop=True, use_monkey=True)
        # wait (up to ~8 s) until the app shows an interactive element
        for _ in range(16):
            time.sleep(0.5)
            xml = self.d.dump_hierarchy()
            if f'package="{self.package}"' in xml and 'clickable="true"' in xml:
                break
        time.sleep(self.settle)

    def restart_app(self) -> None:
        """Stop and relaunch without clearing data (tests persistence)."""
        self.d.app_stop(self.package)
        time.sleep(0.3)
        self.start_app()

    def current(self) -> tuple[str, str]:
        info = self.d.app_current()
        return info.get("package", ""), info.get("activity", "")

    # --- observation ---------------------------------------------------
    def screen(self) -> Screen:
        # Wait until the UI is stable: two consecutive non-empty dumps agree.
        # Avoids reading a half-finished transition (stale or empty screens).
        prev = None
        xml = ""
        for _ in range(6):
            xml = self.d.dump_hierarchy()
            if "<node" in xml and xml == prev:
                break
            prev = xml
            time.sleep(0.4)
        pkg, act = self.current()
        only = self.package if pkg == self.package else None
        return parse_hierarchy(xml, package=pkg, activity=act, only_package=only)

    # --- input ---------------------------------------------------------
    def tap(self, x: int, y: int) -> None:
        self.d.click(x, y)
        time.sleep(self.settle)

    def long_tap(self, x: int, y: int) -> None:
        self.d.long_click(x, y, 0.8)
        time.sleep(self.settle)

    def type_into(self, x: int, y: int, text: str) -> None:
        self.d.click(x, y)
        time.sleep(0.4)
        # set_text goes through the accessibility API (replaces the field content).
        # send_keys injects key events, which fails on recent Android (API 36+).
        field = self.d(focused=True)
        if field.exists:
            field.set_text(text)
        else:
            adb("shell", "input", "text", text.replace(" ", "%s"), serial=self.serial)
        time.sleep(self.settle)

    def swipe(self, fx: int, fy: int, tx: int, ty: int) -> None:
        self.d.swipe(fx, fy, tx, ty, 0.3)
        time.sleep(self.settle)

    def back(self) -> None:
        self.d.press("back")
        time.sleep(self.settle)

    ADB_IME = "com.github.uiautomator2/.AdbKeyboard"

    def use_invisible_keyboard(self) -> None:
        """Use uiautomator2's invisible input method for every run and configuration:
        no soft keyboard covers the app or leaks into the accessibility dump.
        Restore the normal keyboard with `adb shell ime reset`."""
        current = adb("shell", "settings", "get", "secure", "default_input_method",
                      serial=self.serial).strip()
        if current != self.ADB_IME:
            adb("shell", "ime", "enable", self.ADB_IME, serial=self.serial)
            adb("shell", "ime", "set", self.ADB_IME, serial=self.serial)

    def hide_keyboard(self) -> None:
        pass  # the invisible keyboard never shows
