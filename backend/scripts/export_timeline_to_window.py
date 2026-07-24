"""Construye la tabla bug_timeline en db/openj9_window.db (el "issue tale").

Lee los eventos de ciclo de vida minados en el MRR (mrr/openj9.duckdb) y los
materializa, ya filtrados a los bugs de la ventana, como una tabla aditiva en la
sqlite que sirve el backend (mismo patrón que local_coords). Eventos:
  · opened              ← issues.created_at / author_login
  · assigned/unassigned ← issue_events (actor asigna, subject = a quién)  → bug tossing
  · reopened/closed     ← issue_events (actor del 'closed' = closer)      → ground truth
  · labeled/unlabeled   ← label_events  (dinámica de prioridad/etiquetas)

Ejecutar:  cd backend && uv run --with duckdb python scripts/export_timeline_to_window.py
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
rows: list[tuple] = []  # (bug_id, ts, kind, actor, subject, detail)

# opened
for num, created, author in d.execute(
    "SELECT number, created_at, author_login FROM issues WHERE NOT is_pull_request"
).fetchall():
    if num in bug_ids and created is not None:
        rows.append((int(num), iso(created), "opened", author, None, None))

# lifecycle (assigned / unassigned / reopened / closed)
for num, created, etype, actor, subject, commit in d.execute(
    "SELECT issue_number, created_at, event_type, actor_login, subject_login, commit_id FROM issue_events"
).fetchall():
    if num in bug_ids and created is not None:
        rows.append((int(num), iso(created), etype, actor, subject, commit))

# labels (labeled / unlabeled)
for num, created, etype, actor, label in d.execute(
    "SELECT issue_number, created_at, event_type, actor_login, label_name FROM label_events"
).fetchall():
    if num in bug_ids and created is not None:
        rows.append((int(num), iso(created), etype, actor, None, label))

cur = win.cursor()
cur.execute("DROP TABLE IF EXISTS bug_timeline")
cur.execute(
    "CREATE TABLE bug_timeline (bug_id INTEGER, ts TEXT, kind TEXT, actor TEXT, subject TEXT, detail TEXT)"
)
cur.executemany("INSERT INTO bug_timeline VALUES (?,?,?,?,?,?)", rows)
cur.execute("CREATE INDEX ix_bug_timeline_bug ON bug_timeline(bug_id)")
win.commit()

n_bugs = cur.execute("SELECT COUNT(DISTINCT bug_id) FROM bug_timeline").fetchone()[0]
by_kind = cur.execute(
    "SELECT kind, COUNT(*) FROM bug_timeline GROUP BY kind ORDER BY 2 DESC"
).fetchall()
print(f"OK · {len(rows):,} eventos en {n_bugs:,} bugs (de {len(bug_ids):,} de la ventana)")
print("  por tipo: " + ", ".join(f"{k}={c:,}" for k, c in by_kind))
win.close()
