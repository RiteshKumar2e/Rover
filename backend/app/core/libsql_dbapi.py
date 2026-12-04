"""DB-API 2.0 adapter over the official `libsql` driver.

`libsql` (0.1.x) raises a bare ValueError / libsql.Error for every failure, without the standard
DB-API exception hierarchy. SQLAlchemy classifies errors through that hierarchy (IntegrityError,
OperationalError, …), so constraint violations would otherwise escape as untyped ValueErrors.
This module re-exports libsql's connection API and translates errors into sqlite3's DB-API
exception classes, which are the standard ones for the SQLite family.
"""
from __future__ import annotations

import sqlite3

import libsql

apilevel = "2.0"
threadsafety = 1
paramstyle = "qmark"
sqlite_version_info = libsql.sqlite_version_info
sqlite_version = ".".join(str(p) for p in sqlite_version_info)

Warning = sqlite3.Warning
Error = sqlite3.Error
InterfaceError = sqlite3.InterfaceError
DatabaseError = sqlite3.DatabaseError
DataError = sqlite3.DataError
OperationalError = sqlite3.OperationalError
IntegrityError = sqlite3.IntegrityError
InternalError = sqlite3.InternalError
ProgrammingError = sqlite3.ProgrammingError
NotSupportedError = sqlite3.NotSupportedError

_DRIVER_ERRORS = (ValueError, libsql.Error)


def _translate(exc: Exception) -> Exception:
    msg = str(exc)
    low = msg.lower()
    if "constraint failed" in low or "constraint violation" in low:
        return IntegrityError(msg)
    if "syntax error" in low or "no such table" in low or "no such column" in low:
        return OperationalError(msg)
    if "locked" in low or "busy" in low or "connection" in low or "timed out" in low or "hrana" in low:
        return OperationalError(msg)
    return DatabaseError(msg)


class Cursor:
    def __init__(self, raw):
        self._c = raw
        self.arraysize = 1

    def execute(self, sql, parameters=()):
        try:
            self._c.execute(sql, tuple(parameters) if parameters is not None else ())
        except _DRIVER_ERRORS as exc:
            raise _translate(exc) from exc
        return self

    def executemany(self, sql, seq_of_parameters):
        try:
            self._c.executemany(sql, [tuple(p) for p in seq_of_parameters])
        except _DRIVER_ERRORS as exc:
            raise _translate(exc) from exc
        return self

    def fetchone(self):
        return self._c.fetchone()

    def fetchmany(self, size=None):
        return self._c.fetchmany(size or self.arraysize)

    def fetchall(self):
        return self._c.fetchall()

    def close(self):
        try:
            self._c.close()
        except _DRIVER_ERRORS:
            pass

    @property
    def description(self):
        return self._c.description

    @property
    def rowcount(self):
        return self._c.rowcount

    @property
    def lastrowid(self):
        return self._c.lastrowid

    def __iter__(self):
        return iter(self.fetchall())


class Connection:
    def __init__(self, raw):
        self._conn = raw

    def cursor(self):
        return Cursor(self._conn.cursor())

    def execute(self, sql, parameters=()):
        return self.cursor().execute(sql, parameters)

    def commit(self):
        try:
            self._conn.commit()
        except _DRIVER_ERRORS as exc:
            raise _translate(exc) from exc

    def rollback(self):
        try:
            self._conn.rollback()
        except _DRIVER_ERRORS as exc:
            # Turso already ended the transaction (idle stream, dropped connection, autocommit): there is
            # nothing to undo. Raising here would mask the real error and break session cleanup.
            if "no transaction is active" in str(exc).lower():
                return
            raise _translate(exc) from exc

    def close(self):
        try:
            self._conn.close()
        except (_DRIVER_ERRORS, AttributeError):
            pass


def connect(database, **kwargs):
    # Remote Turso goes over HTTP with httpx (releases the GIL while waiting; see hrana_http.py).
    # ROVER_DB_DRIVER=libsql switches back to the native driver for remote databases too.
    import os

    if database.startswith(("libsql://", "http://", "https://")) and os.environ.get("ROVER_DB_DRIVER") != "libsql":
        from app.core import hrana_http

        return hrana_http.Connection(database, kwargs.get("auth_token", ""))
    try:
        return Connection(libsql.connect(database, **kwargs))
    except _DRIVER_ERRORS as exc:
        raise _translate(exc) from exc
