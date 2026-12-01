"""Copy all Rover data from one database to another (e.g. local SQLite -> Turso).

Usage (from backend/):
    1. Point DATABASE_URL (+ TURSO_AUTH_TOKEN) at the *target* and create its schema:
         .venv/Scripts/python -m alembic upgrade head
    2. Copy the data:
         .venv/Scripts/python scripts/migrate_data.py --source sqlite:///./rover.db
       (target defaults to DATABASE_URL / TURSO_AUTH_TOKEN; override with --target / --target-token)

Safety: refuses unless source and target are at the same migration and every target table is
empty; backs up a SQLite source file first; verifies row counts per table and foreign keys.
The source database is never modified. Stop the backend first so no rows are written to the
source while copying.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, insert, select, text  # noqa: E402

import app.models  # noqa: E402,F401  (register tables)
from app.core.config import get_settings  # noqa: E402
from app.core.db import Base, make_engine  # noqa: E402

BATCH = 200


def alembic_version(conn) -> str | None:
    try:
        return conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:
        return None


def _insert_batch(engine, table, batch) -> None:
    with engine.begin() as conn:
        conn.execute(insert(table), batch)


def _retry(fn, tries: int = 4):
    import time

    from sqlalchemy.exc import OperationalError
    for attempt in range(tries):
        try:
            return fn()
        except OperationalError as exc:
            if attempt == tries - 1:
                raise
            print(f"  connection dropped ({str(exc.orig)[:50]}), retrying…")
            time.sleep(1 + attempt)


def main() -> int:
    s = get_settings()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", required=True, help="source DATABASE_URL, e.g. sqlite:///./rover.db")
    ap.add_argument("--source-token", default="", help="auth token if the source is Turso")
    ap.add_argument("--target", default=s.database_url, help="target DATABASE_URL (default: DATABASE_URL)")
    ap.add_argument("--target-token", default=s.turso_auth_token, help="target token (default: TURSO_AUTH_TOKEN)")
    args = ap.parse_args()
    if args.source == args.target:
        print("Source and target are the same database; nothing to do.")
        return 2

    src_engine = make_engine(args.source, args.source_token)
    dst_engine = make_engine(args.target, args.target_token)
    tables = Base.metadata.sorted_tables  # parents before children

    with src_engine.connect() as src, dst_engine.connect() as dst:
        sv, tv = alembic_version(src), alembic_version(dst)
        if sv is None or tv is None or sv != tv:
            print(f"Schema mismatch: source at {sv}, target at {tv}. Run `alembic upgrade head` on both first.")
            return 2
        non_empty = [t.name for t in tables if dst.execute(select(func.count()).select_from(t)).scalar()]
        if non_empty:
            print(f"Target is not empty ({', '.join(non_empty)}). Refusing to overwrite.")
            return 2

    if args.source.startswith("sqlite:///"):
        path = Path(args.source.removeprefix("sqlite:///"))
        if path.exists():
            backup = path.with_suffix(f".{datetime.now():%Y%m%d-%H%M%S}.bak")
            shutil.copy2(path, backup)
            print(f"Backed up source to {backup}")

    counts: dict[str, tuple[int, int]] = {}
    for table in tables:
        with src_engine.connect() as src:
            rows = [dict(r._mapping) for r in src.execute(select(table))]
        if table.name == "deployments":  # self-reference (rollback_of_id): referenced rows first
            rows.sort(key=lambda r: r["created_at"])
        for i in range(0, len(rows), BATCH):
            batch = rows[i:i + BATCH]
            # Short transactions with retry: remote Turso closes long-lived streams.
            _retry(lambda: _insert_batch(dst_engine, table, batch))
        counts[table.name] = (len(rows), 0)

    ok = True
    with src_engine.connect() as src, dst_engine.connect() as dst:
        for table in tables:
            n_src = src.execute(select(func.count()).select_from(table)).scalar()
            n_dst = dst.execute(select(func.count()).select_from(table)).scalar()
            counts[table.name] = (n_src, n_dst)
            ok &= n_src == n_dst
        fk_problems = []
        if dst.dialect.name == "sqlite":
            fk_problems = dst.execute(text("PRAGMA foreign_key_check")).fetchall()
            ok &= not fk_problems

    width = max(len(t) for t in counts)
    for name, (a, b) in counts.items():
        if a or b:
            print(f"  {name.ljust(width)}  source={a:<6} target={b:<6} {'ok' if a == b else 'MISMATCH'}")
    print(f"  foreign key check: {'ok' if not fk_problems else fk_problems[:5]}")
    print("Migration verified." if ok else "Migration FAILED verification; the source is untouched.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
