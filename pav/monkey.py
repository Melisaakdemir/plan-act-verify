"""C0 baseline: Android Monkey with the same action budget and the same crash oracle."""
from __future__ import annotations

from .device import adb


def run_monkey(device, monitor, log, budget: int, seed: int, batch: int = 10) -> dict:
    """Send `budget` random events in batches; after each batch record the activity
    and read the crash buffer, exactly as the agent does after each action."""
    activities: set[str] = set()
    crashes: list[dict] = []
    first_crash_at = None
    sent = 0
    while sent < budget:
        n = min(batch, budget - sent)
        adb("shell", "monkey", "-p", device.package, "-s", str(seed + sent),
            "--throttle", "300", "--pct-syskeys", "0", "-v", str(n),
            serial=device.serial, timeout=120)
        sent += n
        pkg, act = device.current()
        if pkg == device.package:
            activities.add(act)
        else:
            device.start_app()
        for c in monitor.read_crash_log():
            rec = {"at_action": sent, "exception": c.exception, "signature": c.signature,
                   "stack": c.stack[:15]}
            crashes.append(rec)
            first_crash_at = first_crash_at or sent
            log.event("crash", **rec)
            device.start_app()
        log.event("monkey_batch", sent=sent, activity=act)
    return {"actions": sent, "activities": sorted(activities), "crashes": crashes,
            "first_crash_at": first_crash_at}
