"""Enriquece db/openj9_window.db con metadatos/interacción de GitHub del MRR.

El export de la ventana solo trajo title+body+clasificación; aquí añadimos las
señales ricas que ya minamos (para mostrar en la UI más allá del texto):
  · bug_extra        ← author_assoc (rol del reporter), closer, state_reason,
                        ttr_days (tiempo de resolución), reactions, milestone
  · issue_assignees  ← asignados múltiples (más allá del principal)
  · arregla bugs.comment_count (estaba en 0) recontando la tabla comments

Tablas aditivas (patrón local_coords / bug_timeline / comments).

Ejecutar:  cd backend && uv run --with duckdb python scripts/export_bug_extra_to_window.py
"""

import sqlite3
import duckdb

MRR = "/Users/sebastian/Documents/Variety/repotale/mrr/openj9.duckdb"
WIN = "db/openj9_window.db"

win = sqlite3.connect(WIN)
cur = win.cursor()
bug_ids = {int(r[0]) for r in cur.execute("SELECT bug_id FROM bugs")}

d = duckdb.connect(MRR, read_only=True)

# 1) bug_extra
extra = []
for num, assoc, closer, reason, ttr, reacts, milestone in d.execute(
    "SELECT number, author_assoc, closer_login, state_reason, ttr_days, reactions_count, milestone "
    "FROM issues WHERE NOT is_pull_request"
).fetchall():
    if num in bug_ids:
        extra.append((int(num), assoc, closer, reason,
                      float(ttr) if ttr is not None else None,
                      int(reacts or 0), milestone))

cur.execute("DROP TABLE IF EXISTS bug_extra")
cur.execute(
    "CREATE TABLE bug_extra (bug_id INTEGER PRIMARY KEY, author_assoc TEXT, closer TEXT, "
    "state_reason TEXT, ttr_days REAL, reactions INTEGER, milestone TEXT)"
)
cur.executemany("INSERT INTO bug_extra VALUES (?,?,?,?,?,?,?)", extra)

# 2) issue_assignees (asignados múltiples) — la tabla del MRR usa issue_id global → map a number
assignees = []
for num, login in d.execute(
    "SELECT i.number, a.assignee_login FROM issue_assignees a "
    "JOIN issues i ON i.id = a.issue_id WHERE NOT i.is_pull_request"
).fetchall():
    if num in bug_ids and login:
        assignees.append((int(num), login))

cur.execute("DROP TABLE IF EXISTS issue_assignees")
cur.execute("CREATE TABLE issue_assignees (bug_id INTEGER, login TEXT)")
cur.executemany("INSERT INTO issue_assignees VALUES (?,?)", assignees)
cur.execute("CREATE INDEX ix_assignees_bug ON issue_assignees(bug_id)")

# 3) arreglar bugs.comment_count desde la tabla comments (estaba en 0)
cur.execute(
    "UPDATE bugs SET comment_count = ("
    "  SELECT COUNT(*) FROM comments c WHERE c.bug_id = bugs.bug_id)"
)

# 3b) poblar bugs.creation_time desde el evento 'opened' del timeline (estaba NULL)
cur.execute(
    "UPDATE bugs SET creation_time = ("
    "  SELECT MIN(t.ts) FROM bug_timeline t WHERE t.bug_id = bugs.bug_id AND t.kind='opened') "
    "WHERE EXISTS (SELECT 1 FROM bug_timeline t WHERE t.bug_id=bugs.bug_id AND t.kind='opened')"
)
win.commit()

n_cc = cur.execute("SELECT COUNT(*) FROM bugs WHERE comment_count > 0").fetchone()[0]
print(f"OK · bug_extra: {len(extra):,} · issue_assignees: {len(assignees):,} filas")
print(f"     comment_count corregido: {n_cc:,} bugs con >0 comentarios")
win.close()
