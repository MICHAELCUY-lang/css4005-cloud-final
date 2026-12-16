"""Run once with the schema-owner DB_URL, before deploying the DML-only app role."""

import os

from app.config import load_settings
from app.db import Database


def main() -> None:
    os.environ.setdefault("AUTO_CREATE_SCHEMA", "false")
    settings = load_settings()
    database = Database(settings.db_url)
    try:
        database.create_schema()
    finally:
        database.engine.dispose()
    print("Schema initialized. Deploy the application with the app_rw credentials.")


if __name__ == "__main__":
    main()
