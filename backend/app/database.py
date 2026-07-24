import os
import sqlite3
from pathlib import Path
from typing import Generator

# Dataset por defecto: la ventana OpenJ9 2020-2024 (db/openj9_window.db).
# Configurable por env (BUGSREPO_DB) para servir otros datasets
# (p. ej. Mozilla Bugzilla en db/bugsrepo.db) sin tocar el default.
_default = Path(__file__).parent.parent / "db" / "openj9_window.db"
DB_PATH = Path(os.environ.get("BUGSREPO_DB", _default))


def get_db() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
