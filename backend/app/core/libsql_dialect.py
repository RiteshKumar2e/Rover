"""SQLAlchemy dialect for Turso / libSQL using the official `libsql` Python driver.

Why not `sqlalchemy-libsql`? Its latest release (0.2.0) depends on `libsql-experimental`, which
has no Windows wheels and fails to build there. The official `libsql` package (same driver,
renamed) ships wheels for Linux, macOS and Windows and is a DB-API 2.0 module with the same
connection semantics as `sqlite3`, so the stock SQLite dialect works on top of it.

URLs (registered as `sqlite+libsql`):
  sqlite+libsql://<db>-<org>.turso.io?secure=true   Turso over TLS (auth token via connect_args)
  sqlite+libsql:///relative/or/absolute/file.db     local libSQL file
"""
from __future__ import annotations

from sqlalchemy.dialects import registry
from sqlalchemy.dialects.sqlite.pysqlite import SQLiteDialect_pysqlite
from sqlalchemy.engine import URL


class SQLiteDialect_libsql(SQLiteDialect_pysqlite):
    driver = "libsql"
    supports_statement_cache = True

    @classmethod
    def import_dbapi(cls):
        from app.core import libsql_dbapi

        return libsql_dbapi

    @classmethod
    def get_pool_class(cls, url: URL):
        """Always a QueuePool (one exclusive connection per checkout).

        The inherited pysqlite logic sees a remote Turso URL as having no database file and picks
        SingletonThreadPool (meant for ``:memory:``). With more than ``pool_size`` (5) request threads,
        that pool closes connections other threads are still using, and the libsql driver panics
        (``Option::unwrap()`` on ``None``). That surfaced as random 500s on parallel dashboard requests
        (deploys, metrics, regions, logs).
        """
        from sqlalchemy.pool import QueuePool

        return QueuePool

    def create_connect_args(self, url: URL):
        opts = dict(url.query)
        if url.host:  # remote Turso database
            scheme = "libsql" if opts.pop("secure", "true").lower() in ("true", "1") else "http"
            port = f":{url.port}" if url.port else ""
            return [f"{scheme}://{url.host}{port}"], {}
        return [url.database or ":memory:"], {}

    def on_connect(self):
        # pysqlite registers Python functions (REGEXP) through create_function, which the
        # libsql connection does not offer. Rover does not use REGEXP.
        return None

    def get_isolation_level(self, dbapi_connection):
        return "SERIALIZABLE"

    def set_isolation_level(self, dbapi_connection, level):
        if level != "SERIALIZABLE":
            raise NotImplementedError("libSQL connections only support SERIALIZABLE isolation")


registry.register("sqlite.libsql", __name__, "SQLiteDialect_libsql")
