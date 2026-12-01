"""Database behaviour that must hold on SQLite, libSQL (Turso) and PostgreSQL."""
import os
import threading

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.db import SessionLocal, engine, resolve_database_url
from app.models import Organization, OrganizationMember, Project, User
from app.models.base import new_id


def test_expected_driver_is_in_use():
    assert engine.dialect.driver == "libsql"  # Turso's engine, even for the throwaway test database


@pytest.mark.parametrize("url", ["", "sqlite:///./rover.db", "sqlite+libsql:///local.db", "postgresql+psycopg://u:p@h/db"])
def test_server_refuses_anything_but_turso(monkeypatch, url):
    from app.core.config import Settings

    monkeypatch.setenv("ROVER_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "tok")
    with pytest.raises(ValueError, match="DATABASE_URL"):
        Settings()
    monkeypatch.setenv("DATABASE_URL", "libsql://rover-acme.turso.io")
    assert Settings().database_url.startswith("libsql://")
    monkeypatch.delenv("TURSO_AUTH_TOKEN")
    with pytest.raises(ValueError, match="TURSO_AUTH_TOKEN"):
        Settings()


def test_turso_url_mapping_keeps_token_out_of_url():
    url, args = resolve_database_url("libsql://rover-acme.turso.io", "tok-123")
    assert url == "sqlite+libsql://rover-acme.turso.io?secure=true"
    assert args == {"auth_token": "tok-123"} and "tok-123" not in url
    assert resolve_database_url("sqlite:///x.db")[1] == {"check_same_thread": False}
    assert resolve_database_url("postgresql+psycopg://u:p@h/db") == ("postgresql+psycopg://u:p@h/db", {})


def _org(db, name="Acme"):
    org = Organization(name=name, slug=f"{name.lower()}-{new_id()[:6]}")
    db.add(org)
    db.flush()
    return org


def test_crud_roundtrip():
    with SessionLocal() as db:
        org = _org(db)
        p = Project(organization_id=org.id, name="Web")
        db.add(p)
        db.commit()
        p.name = "Web 2"
        db.commit()
    with SessionLocal() as db:
        got = db.scalar(select(Project).where(Project.name == "Web 2"))
        assert got and got.created_at.tzinfo is not None  # timestamps come back timezone-aware
        db.delete(got)
        db.commit()
        assert db.scalar(select(Project).where(Project.name == "Web 2")) is None


def test_foreign_keys_enforced_and_cascade():
    with SessionLocal() as db:
        db.add(Project(organization_id="does-not-exist", name="Orphan"))
        with pytest.raises(IntegrityError):
            db.commit()
    with SessionLocal() as db:
        org = _org(db)
        db.add(Project(organization_id=org.id, name="Child"))
        db.commit()
        db.delete(org)
        db.commit()
        assert db.scalar(select(Project).where(Project.name == "Child")) is None  # ON DELETE CASCADE


def test_unique_constraints():
    with SessionLocal() as db:
        db.add_all([User(email="dup@example.com", password_hash="x"), User(email="dup@example.com", password_hash="y")])
        with pytest.raises(IntegrityError):
            db.commit()
    with SessionLocal() as db:
        org = _org(db)
        u = User(email="m@example.com", password_hash="x")
        db.add(u)
        db.flush()
        db.add_all([OrganizationMember(organization_id=org.id, user_id=u.id),
                    OrganizationMember(organization_id=org.id, user_id=u.id)])
        with pytest.raises(IntegrityError):
            db.commit()


def test_concurrent_writes_and_reads():
    with SessionLocal() as db:
        org_id = _org(db).id
        db.commit()
    errors = []

    def write(i):
        try:
            with SessionLocal() as db:
                db.add(Project(organization_id=org_id, name=f"p{i}"))
                db.commit()
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=write, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors
    with SessionLocal() as db:
        assert db.query(Project).filter_by(organization_id=org_id).count() == 8
