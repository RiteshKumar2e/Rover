# Rover database: Turso

All Rover data lives in **Turso** (libSQL). There is no local database file and no database
container. Rover talks to Turso through SQLAlchemy (models, queries, Alembic migrations) using the
official `libsql` driver.

`backend/.env`:
```
DATABASE_URL=libsql://<db>-<org>.turso.io
TURSO_AUTH_TOKEN=<token>
```

The server **refuses to start** unless `DATABASE_URL` is a Turso URL and the token is set
(`app/core/config.py`). Local SQLite files and other databases are rejected, so the app can never
silently fall back to a local database. The auth token is passed to the driver as a connection
argument. It is never put in the URL, logged, or exposed to the frontend.

On startup the backend logs which database it uses, for example
`Database: libsql://rover-<org>.turso.io`. If a terminal still has `DATABASE_URL` or
`ROVER_DISABLE_DOTENV` set, those shell values override `backend/.env`; startup then fails with a
message saying how to remove them:

```powershell
Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
Remove-Item Env:ROVER_DISABLE_DOTENV -ErrorAction SilentlyContinue
```

Docker Compose uses the same Turso database: the API and worker read `backend/.env`, and only
`REDIS_URL` is overridden for the compose network.

## Tests
Tests never touch your Turso database. `ROVER_ENV=test` lets them use a throwaway libSQL file
(Turso's engine) in a temp folder, which is created and deleted per run. To run them against a
throwaway libSQL server instead:
`ROVER_TEST_DATABASE_URL=sqlite+libsql://127.0.0.1:18080?secure=false`.

## Why a custom dialect
Turso's `sqlalchemy-libsql` 0.2.0 depends on `libsql-experimental`, which has no Windows wheels and
fails to build there. Rover instead uses the official **`libsql`** driver (wheels for Linux, macOS,
Windows) through two small modules:

- `backend/app/core/libsql_dialect.py`: SQLAlchemy's SQLite dialect (libSQL is SQLite-compatible) with `libsql` as driver.
- `backend/app/core/libsql_dbapi.py`: maps libsql's untyped errors to standard DB-API exceptions,
  so a duplicate email raises `IntegrityError`.

## Set up Turso
1. Create an account at https://turso.tech and install the CLI (Windows: use WSL):
   `curl -sSfL https://get.tur.so/install.sh | bash`, then `turso auth login`.
2. Create a database: `turso db create rover`
3. Get its URL: `turso db show rover --url` → `libsql://rover-<org>.turso.io`
4. Create a token: `turso db tokens create rover`
5. Put both in `backend/.env` (see above). The Turso dashboard can also create them: Databases → your database → Connect.
6. Create or upgrade the schema: `cd backend; .venv\Scripts\python -m alembic upgrade head`
7. Start Rover. On startup the backend logs an error if the database is behind the code.

## Copy data between Turso databases
`scripts/migrate_data.py` copies every table in foreign-key order, verifies row counts and foreign
keys, and refuses to write into a non-empty target. The source is never changed.

```powershell
cd backend
# target = backend/.env (DATABASE_URL / TURSO_AUTH_TOKEN), schema created first:
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python scripts\migrate_data.py --source libsql://<old-db>-<org>.turso.io --source-token <token>
```

The old local `rover.db` was merged into Turso on 2026-12-01 and deleted. A backup is kept outside
the project at `D:\DevCache\rover-backups\`.

## Limitations to know
- **Single writer.** libSQL serializes writes. Fine for this stage; the API and the build worker both write.
- **Latency.** Every query is a network round trip to Turso. Choose a Turso region close to the API
  server (the current database is in `aws-ap-south-1`, Mumbai).
- **Foreign keys** are enabled per connection by Rover (`PRAGMA foreign_keys=ON`) and verified by tests.
- **Timestamps** are stored as text and always returned as UTC-aware datetimes.
- **JSON** columns are stored as text; Rover does not query inside JSON in SQL.
- **Isolation**: libSQL connections run serializable transactions only.
- **Schema changes**: migrations use plain `ADD COLUMN` where possible; Alembic runs without a
  wrapping transaction on Turso, so keep migrations small.
- **Windows**: `libsql` is a native wheel; if `pip`/`uv` ever tries to compile it, pin `libsql==0.1.11`.
