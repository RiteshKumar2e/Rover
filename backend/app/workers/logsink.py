"""Buffered writer of LogLine rows with secret masking."""
from __future__ import annotations

import logging
import re
import threading
import time

from app.core import db as dbmod
from app.models import LogLine
from app.models.base import utcnow

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_ERROR = re.compile(r"\b(error|err!|fatal|exception|traceback|failed)\b", re.IGNORECASE)
_WARN = re.compile(r"\b(warn|warning|deprecated)\b", re.IGNORECASE)


PLATFORM_PREFIX = "==> "
log = logging.getLogger("rover.logsink")
# Each flush is a round trip to the database (~250 ms to a remote Turso). Batching keeps build output from
# turning into hundreds of writes; the live log viewer still updates about once a second.
FLUSH_LINES = 200
FLUSH_SECONDS = 1.0


def classify(message: str) -> str:
    if _ERROR.search(message):
        return "error"
    if _WARN.search(message):
        return "warn"
    return "info"


class LogSink:
    def __init__(self, service_id: str, deployment_id: str | None, stream: str, secrets: list[str] | None = None):
        self.service_id, self.deployment_id, self.stream = service_id, deployment_id, stream
        # Mask longer secrets first so overlapping values are fully hidden.
        self.secrets = sorted({s for s in (secrets or []) if len(s) >= 4}, key=len, reverse=True)
        self._buf: list[LogLine] = []
        self._lock = threading.Lock()
        self._last_flush = time.monotonic()

    def mask(self, message: str) -> str:
        for s in self.secrets:
            message = message.replace(s, "********")
        return message

    def __call__(self, message: str, level: str | None = None, ts=None) -> None:
        message = self.mask(_ANSI.sub("", message))[:8000]
        if not message.strip():
            return
        with self._lock:
            self._buf.append(LogLine(service_id=self.service_id, deployment_id=self.deployment_id,
                                     stream=self.stream, level=level or classify(message), message=message,
                                     ts=ts or utcnow()))
            due = len(self._buf) >= FLUSH_LINES or time.monotonic() - self._last_flush > FLUSH_SECONDS
        if due:
            self.flush()

    def step(self, message: str, level: str | None = None) -> None:
        """A message written by Rover itself (not process output), marked with "==>" so the log
        viewer can tell platform steps from what the build or app printed."""
        self(f"{PLATFORM_PREFIX}{message}", level)

    def flush(self) -> None:
        with self._lock:
            buf, self._buf = self._buf, []
            self._last_flush = time.monotonic()
        if not buf:
            return

        def write() -> None:
            rows = [LogLine(service_id=r.service_id, deployment_id=r.deployment_id, stream=r.stream, level=r.level,
                            message=r.message, ts=r.ts) for r in buf]  # fresh objects: safe to retry
            with dbmod.AutocommitSession() as db:
                db.add_all(rows)
                db.commit()

        try:
            dbmod.with_db_retry(write)
        except Exception as exc:  # noqa: BLE001 - a lost log batch must never fail the build or kill its reader
            log.warning("dropped %d %s log lines: %s", len(buf), self.stream, str(exc)[:200])
