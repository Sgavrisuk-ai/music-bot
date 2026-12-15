"""Міграції Alembic: застосовуються, збігаються з моделями, відкочуються (на SQLite)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine

from database import models  # noqa: F401
from database.base import Base

ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {
    "users", "sources", "tracks", "licenses", "searches", "search_cache",
    "favorites", "downloads", "statistics",
}


def _cfg(db: Path) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["sqlalchemy_url"] = f"sqlite+aiosqlite:///{db}"
    return cfg


def _tables(db: Path) -> set[str]:
    with sqlite3.connect(db) as con:
        return {r[0] for r in con.execute("select name from sqlite_master where type='table'")}


def test_upgrade_creates_all_tables_and_matches_models(tmp_path):
    db = tmp_path / "m.db"
    command.upgrade(_cfg(db), "head")
    assert EXPECTED <= _tables(db)
    engine = create_engine(f"sqlite:///{db}")
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == [], f"Міграція розходиться з моделями: {diff}"


def test_upgrade_twice_is_safe_and_downgrade_works(tmp_path):
    db = tmp_path / "m2.db"
    cfg = _cfg(db)
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")  # повторний запуск (entrypoint запускає щоразу)
    command.downgrade(cfg, "base")
    assert _tables(db) - {"alembic_version"} == set()


def test_unique_constraints_exist(tmp_path):
    db = tmp_path / "m3.db"
    command.upgrade(_cfg(db), "head")
    with sqlite3.connect(db) as con:
        ddl = {r[0]: r[1] for r in con.execute("select name, sql from sqlite_master where type='table'")}
    assert "uq_tracks_source_external" in ddl["tracks"]
    assert "uq_statistics_day_metric" in ddl["statistics"]
