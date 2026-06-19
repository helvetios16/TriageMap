import os
import sqlite3
from pathlib import Path
from typing import Generator

# DB configurable por env (BUGSREPO_DB) para servir distintos datasets
# (p. ej. la DB de muestra v2) sin tocar la de producción.
_default = Path(__file__).parent.parent / "db" / "bugsrepo.db"
DB_PATH = Path(os.environ.get("BUGSREPO_DB", _default))


def get_db() -> Generator[sqlite3.Connection, None, None]:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
