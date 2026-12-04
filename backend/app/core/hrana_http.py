"""DB-API 2.0 driver for remote Turso/libSQL over HTTP (Hrana v2 `/v2/pipeline`), built on httpx.

Why this exists: the official `libsql` driver (0.1.11, the newest release) holds Python's GIL for a whole
network round trip. While one thread waited on Turso, every other thread AND the event loop stopped
(measured: a 1 ms main-thread timer stalled a median 900 ms). The API therefore served one query at a
time, and one hung query froze the whole process. httpx releases the GIL while it waits on the network,
and every request here has a timeout.

Semantics follow `sqlite3` / `libsql` (what SQLAlchemy's pysqlite dialect expects):
  * not autocommit: INSERT/UPDATE/DELETE/REPLACE outside a transaction first issue BEGIN; the transaction
    lives on one Hrana stream (identified by its baton) until COMMIT or ROLLBACK;
  * outside a transaction every statement is one self-contained HTTP request (open, execute, close);
  * connection-level PRAGMAs (foreign_keys=ON) are replayed at the start of every new stream, because a
    stream is the server-side connection and does not outlive its request outside a transaction.
Local files (sqlite+libsql:///path) keep using the `libsql` driver; see libsql_dbapi.connect().
"""
from __future__ import annotations

import base64
import logging
import re
import sqlite3
import threading

import httpx

# httpx logs every request at INFO: that would be one log line per database query on every request.
logging.getLogger("httpx").setLevel(logging.WARNING)

_CONNECT_TIMEOUT = 5.0
_READ_TIMEOUT = 30.0  # migrations and large reads; a stuck request fails instead of hanging forever

_clients: dict[str, httpx.Client] = {}
_clients_lock = threading.Lock()


def _client(base_url: str, auth_token: str) -> httpx.Client:
    """One keep-alive HTTP client per database, shared by all pooled connections (httpx is thread-safe)."""
    key = f"{base_url}|{auth_token}"
    with _clients_lock:
        c = _clients.get(key)
        if c is None:
            headers = {"Authorization": f"Bearer {auth_token}"} if auth_token else {}
            c = httpx.Client(base_url=base_url, headers=headers,
                             timeout=httpx.Timeout(_READ_TIMEOUT, connect=_CONNECT_TIMEOUT),
                             limits=httpx.Limits(max_connections=100, max_keepalive_connections=50))
            _clients[key] = c
        return c


def http_base_url(database: str) -> str:
    """libsql://host -> https://host; http://host and https://host are kept."""
    if database.startswith("libsql://"):
        return "https://" + database[len("libsql://"):].rstrip("/")
    return database.rstrip("/")


# ---- values -----------------------------------------------------------------------------------
def _encode(v) -> dict:
    if v is None:
        return {"type": "null"}
    if isinstance(v, bool):
        return {"type": "integer", "value": "1" if v else "0"}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    if isinstance(v, (bytes, bytearray, memoryview)):
        return {"type": "blob", "base64": base64.b64encode(bytes(v)).decode().rstrip("=")}
    return {"type": "text", "value": str(v)}


def _decode(v: dict):
    t = v.get("type")
    if t == "null":
        return None
    if t == "integer":
        return int(v["value"])
    if t == "float":
        return float(v["value"])
    if t == "text":
        return v["value"]
    if t == "blob":
        b = v.get("base64", "")
        return base64.b64decode(b + "=" * (-len(b) % 4))
    raise sqlite3.InterfaceError(f"Hrana: unknown value type {t!r}")


def _error(message: str) -> Exception:
    """Map a server error to the sqlite3 exception classes (the same mapping as libsql_dbapi)."""
    from app.core.libsql_dbapi import _translate

    return _translate(Exception(f"Hrana: {message}"))


_DML = re.compile(r"^\s*(INSERT|UPDATE|DELETE|REPLACE)\b", re.IGNORECASE)
_BEGIN = re.compile(r"^\s*BEGIN\b", re.IGNORECASE)
_END = re.compile(r"^\s*(COMMIT|END|ROLLBACK)\b(?!\s+TO)", re.IGNORECASE)
_PRAGMA_SET = re.compile(r"^\s*PRAGMA\s+\w+\s*=", re.IGNORECASE)


def _stmt(sql: str, params) -> dict:
    return {"type": "execute", "stmt": {"sql": sql, "args": [_encode(p) for p in (params or ())], "want_rows": True}}


class Connection:
    def __init__(self, database: str, auth_token: str = ""):
        self._http = _client(http_base_url(database), auth_token)
        self._baton: str | None = None
        self._base_url: str | None = None  # the server may pin a stream to another URL
        self._pragmas: list[str] = []
        self.in_transaction = False
        self.autocommit = False
        self.isolation_level = ""  # sqlite3 compatibility; None behaves like autocommit
        self.closed = False

    # -- transport --
    def _pipeline(self, requests: list[dict], keep_open: bool) -> list[dict]:
        if self.closed:
            raise sqlite3.ProgrammingError("Cannot operate on a closed database.")
        new_stream = self._baton is None
        prefix = [_stmt(p, ()) for p in self._pragmas] if new_stream else []
        body = {"baton": self._baton, "requests": prefix + requests + ([] if keep_open else [{"type": "close"}])}
        url = (self._base_url or "") + "/v2/pipeline"
        try:
            r = self._http.post(url, json=body)
        except httpx.TimeoutException as exc:
            self._reset_stream()
            raise sqlite3.OperationalError(f"Hrana: http error: timed out ({type(exc).__name__})") from exc
        except httpx.HTTPError as exc:
            self._reset_stream()
            raise sqlite3.OperationalError(f"Hrana: http error: error sending request: {exc}") from exc
        if r.status_code != 200:
            self._reset_stream()
            try:
                detail = r.json().get("error") or r.text
            except ValueError:
                detail = r.text
            low = str(detail).lower()
            kind = "stream expired" if ("stream" in low or "baton" in low) else f"http error {r.status_code}"
            raise sqlite3.OperationalError(f"Hrana: {kind}: {str(detail)[:300]}")
        data = r.json()
        if keep_open:
            self._baton = data.get("baton")
            self._base_url = data.get("base_url") or self._base_url
        else:
            self._reset_stream()
        results = data.get("results", [])[len(prefix):]
        for res in data.get("results", [])[:len(prefix)]:
            if res.get("type") == "error":
                raise _error(res["error"].get("message", "pragma failed"))
        return results

    def _reset_stream(self) -> None:
        self._baton = None
        self._base_url = None
        self.in_transaction = False

    def _run(self, statements: list[tuple[str, tuple]]) -> list[dict]:
        """Execute statements in order; returns each statement's result, raising on the first error."""
        first = statements[0][0]
        if (not self.in_transaction and not self.autocommit and self.isolation_level is not None
                and _DML.match(first)):
            statements = [("BEGIN", ())] + statements
            self.in_transaction = True
            implicit_begin = True
        else:
            implicit_begin = False
        if _BEGIN.match(first):
            self.in_transaction = True
        ends = _END.match(first) is not None
        keep_open = self.in_transaction and not ends
        try:
            results = self._pipeline([_stmt(s, p) for s, p in statements], keep_open=keep_open)
        except Exception:
            if implicit_begin:
                self.in_transaction = self._baton is not None
            raise
        if ends:
            self._reset_stream()
        out = []
        for res in results[: len(statements)]:
            if res.get("type") == "error":
                if implicit_begin and len(out) == 0:  # BEGIN itself failed
                    self._reset_stream()
                raise _error(res["error"].get("message", "statement failed"))
            out.append(res["response"]["result"])
        return out[1:] if implicit_begin else out

    # -- DB-API --
    def cursor(self) -> "Cursor":
        return Cursor(self)

    def execute(self, sql, parameters=()):
        return self.cursor().execute(sql, parameters)

    def commit(self) -> None:
        if self.in_transaction:
            self._run([("COMMIT", ())])

    def rollback(self) -> None:
        if not self.in_transaction:
            return
        try:
            self._run([("ROLLBACK", ())])
        except sqlite3.Error:
            # The stream is gone (expired, dropped): the server already discarded the transaction.
            self._reset_stream()

    def close(self) -> None:
        if self.closed:
            return
        if self._baton is not None:
            try:
                self._pipeline([], keep_open=False)  # closes the open stream (rolls back)
            except sqlite3.Error:
                pass
        self._reset_stream()
        self.closed = True


class Cursor:
    arraysize = 1

    def __init__(self, conn: Connection):
        self._conn = conn
        self._rows: list[tuple] = []
        self._pos = 0
        self.description = None
        self.rowcount = -1
        self.lastrowid = None

    def _load(self, result: dict) -> None:
        cols = result.get("cols") or []
        self.description = tuple((c.get("name"), None, None, None, None, None, None) for c in cols) or None
        self._rows = [tuple(_decode(v) for v in row) for row in result.get("rows") or []]
        self._pos = 0
        self.rowcount = result.get("affected_row_count", -1) if not cols else -1
        rid = result.get("last_insert_rowid")
        self.lastrowid = int(rid) if rid is not None else None

    def execute(self, sql, parameters=()):
        if _PRAGMA_SET.match(sql) and not parameters and sql not in self._conn._pragmas:
            self._conn._pragmas.append(sql)
        self._load(self._conn._run([(sql, tuple(parameters or ()))])[0])
        return self

    def executemany(self, sql, seq_of_parameters):
        params = [tuple(p) for p in seq_of_parameters]
        if not params:
            self.rowcount = 0
            return self
        results = self._conn._run([(sql, p) for p in params])
        self.description = None
        self._rows, self._pos = [], 0
        self.rowcount = sum(r.get("affected_row_count", 0) for r in results)
        return self

    def fetchone(self):
        if self._pos >= len(self._rows):
            return None
        row = self._rows[self._pos]
        self._pos += 1
        return row

    def fetchmany(self, size=None):
        n = size or self.arraysize
        rows = self._rows[self._pos:self._pos + n]
        self._pos += len(rows)
        return rows

    def fetchall(self):
        rows = self._rows[self._pos:]
        self._pos = len(self._rows)
        return rows

    def close(self) -> None:
        self._rows = []

    def __iter__(self):
        return iter(self.fetchall())
