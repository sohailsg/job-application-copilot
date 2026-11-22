"""Run schema migrations as copilot_owner (TDD 4.4). Called once at API start, before uvicorn."""
from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config

from .. import config


def upgrade() -> None:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", config.database_url("DB_OWNER_USER", "DB_OWNER_PASSWORD"))
    command.upgrade(cfg, "head")


if __name__ == "__main__":
    upgrade()
