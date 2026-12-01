"""Subprocess runner with streaming output, cancellation and timeouts.

Abstracted so engine logic can be tested without Docker or git installed.
"""
from __future__ import annotations

import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable, Protocol

LineSink = Callable[[str], None]
CancelCheck = Callable[[], bool]


class CommandCancelled(RuntimeError):
    pass


class CommandTimeout(RuntimeError):
    pass


@dataclass
class CommandResult:
    returncode: int
    output: str = ""


class Runner(Protocol):
    def run(self, args: list[str], *, on_line: LineSink | None = None, timeout: float = 600,
            should_cancel: CancelCheck | None = None, cwd: str | None = None,
            env: dict[str, str] | None = None, capture: bool = False) -> CommandResult: ...


class SubprocessRunner:
    def run(self, args, *, on_line=None, timeout=600, should_cancel=None, cwd=None, env=None, capture=False):
        proc = subprocess.Popen(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", bufsize=1)
        captured: list[str] = []

        def pump():
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.rstrip("\n")
                if capture:
                    captured.append(line)
                if on_line:
                    on_line(line)

        t = threading.Thread(target=pump, daemon=True)
        t.start()
        deadline = time.monotonic() + timeout
        while proc.poll() is None:
            if should_cancel and should_cancel():
                proc.kill()
                t.join(5)
                raise CommandCancelled("Cancelled")
            if time.monotonic() > deadline:
                proc.kill()
                t.join(5)
                raise CommandTimeout(f"Timed out after {int(timeout)}s")
            time.sleep(0.25)
        t.join(10)
        return CommandResult(proc.returncode, "\n".join(captured))
