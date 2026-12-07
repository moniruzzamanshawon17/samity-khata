"""Fresh database for the browser (Playwright) tests: drop, create, migrate, seed.

Only ever touches the database named in DB_NAME, and refuses unless that name
ends in "_e2e", so it can't wipe a development or production database.

    DB_NAME=samity_khata_e2e python -m scripts.e2e_reset
"""

import asyncio
import sys
from pathlib import Path

import asyncpg
from alembic.config import Config

from alembic import command
from app.core.config import get_settings

ROOT = Path(__file__).resolve().parents[1]


async def recreate(name: str) -> None:
    s = get_settings()
    conn = await asyncpg.connect(
        user=s.DB_USER, password=s.DB_PASSWORD.get_secret_value(), host=s.DB_HOST, port=s.DB_PORT, database="postgres"
    )
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        await conn.execute(f'CREATE DATABASE "{name}"')
    finally:
        await conn.close()


def main() -> None:
    name = get_settings().DB_NAME
    if not name.endswith("_e2e"):
        sys.exit(f"Refusing to reset {name!r}: DB_NAME must end in _e2e")
    asyncio.run(recreate(name))
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "alembic"))
    command.upgrade(config, "head")

    from scripts.seed import main as seed

    seed()


if __name__ == "__main__":
    main()
