"""Run once before the API's worker processes start: migrations and seed data.

    python -m app.prestart && ROVER_STARTUP_DONE=1 exec uvicorn app.main:app --workers N ...

Each uvicorn worker would otherwise run these in its own start-up, all at the same moment.
"""
from __future__ import annotations

from app.main import _report_database_source, run_startup_tasks

if __name__ == "__main__":
    _report_database_source()
    run_startup_tasks(seed_in_background=False)
