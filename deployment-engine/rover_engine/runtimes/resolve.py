"""Merge a saved service configuration with a fresh detection.

Rules (the user's choices always win):
* A field in ``overridden`` is used exactly as saved, even when empty.
* Any other field follows the new suggestion when the saved value is empty or still equals the
  previous suggestion (i.e. Rover filled it in). A non-empty value that differs from the previous
  suggestion was typed by the user before overrides were tracked, so it is kept.
* Suggestions only apply when they are for the runtime being built.
"""
from __future__ import annotations

from dataclasses import dataclass, field

COMMAND_FIELDS = ("build_command", "start_command", "publish_directory")


@dataclass
class Resolution:
    config: dict
    changed: list[tuple[str, str, str]] = field(default_factory=list)  # (field, old, new)
    kept_overrides: list[str] = field(default_factory=list)


def _follows(name: str, saved, overridden: set[str], previous: dict | None) -> bool:
    if name in overridden:
        return False
    if saved in ("", None, "auto"):
        return True
    return previous is not None and saved == previous.get(name if name != "runtime" else "runtime")


def resolve(saved: dict, overridden: list[str] | None, previous: dict | None, new: dict | None) -> Resolution:
    cfg = dict(saved)
    over = set(overridden or [])
    res = Resolution(cfg)
    if new is None:
        return res

    runtime = cfg.get("runtime") or "auto"
    # "auto" is never a choice to keep, even when the form marked the field as edited (e.g. a service created
    # while repository inspection was unavailable): it always takes the detected runtime.
    follows = runtime == "auto" or _follows("runtime", runtime, over, previous)
    if new.get("supported", True) and follows and new.get("runtime") != runtime:
        if runtime != "auto":
            res.changed.append(("runtime", runtime, new["runtime"]))
        cfg["runtime"] = runtime = new["runtime"]
    if new.get("runtime") != runtime:
        return res

    for name in COMMAND_FIELDS:
        old, suggested = cfg.get(name) or "", new.get(name) or ""
        if name in over:
            if old != suggested:
                res.kept_overrides.append(name)
            continue
        if _follows(name, old, over, previous) and suggested and suggested != old:
            if old:
                res.changed.append((name, old, suggested))
            cfg[name] = suggested
    return res
