"""Exporta los comentarios (hilo de discusión) a db/openj9_window.db.

Trae de mrr/openj9.duckdb los comentarios de los bugs de la ventana con la señal
de interacción: autor, rol en el proyecto (author_assoc: MEMBER/CONTRIBUTOR/NONE),
fecha y reacciones. Tabla aditiva (mismo patrón que local_coords / bug_timeline);
el endpoint /report/{id}/comments la detecta sola.

Ejecutar:  cd backend && uv run --with duckdb python scripts/export_comments_to_window.py
"""

import sqlite3
import duckdb

MRR = "/Users/sebastian/Documents/Variety/repotale/mrr/openj9.duckdb"
WIN = "db/openj9_window.db"


def iso(ts):
    return ts.isoformat() if ts is not None else None


win = sqlite3.connect(WIN)
bug_ids = {int(r[0]) for r in win.execute("SELECT bug_id FROM bugs")}

d = duckdb.connect(MRR, read_only=True)
rows = []
for cid, num, author, assoc, created, body, reacts in d.execute(
    "SELECT id, issue_number, author_login, author_assoc, created_at, body, reactions_count "
    "FROM comments"
).fetchall():
    if num in bug_ids:
        rows.append((int(cid), int(num), author, iso(created), body, assoc, int(reacts or 0)))

cur = win.cursor()
cur.execute("DROP TABLE IF EXISTS comments")
cur.execute(
    "CREATE TABLE comments ("
    "id INTEGER PRIMARY KEY, bug_id INTEGER, creator TEXT, time TEXT, "
    "text TEXT, author_assoc TEXT, reactions INTEGER)"
)
cur.executemany("INSERT INTO comments VALUES (?,?,?,?,?,?,?)", rows)
cur.execute("CREATE INDEX ix_comments_bug ON comments(bug_id)")
win.commit()

n_bugs = cur.execute("SELECT COUNT(DISTINCT bug_id) FROM comments").fetchone()[0]
print(f"OK · {len(rows):,} comentarios en {n_bugs:,} bugs (de {len(bug_ids):,} de la ventana)")
win.close()
