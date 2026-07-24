"""Genera la tabla local_coords para db/openj9_window.db.

Replica EXACTAMENTE compute_local_layout() de precompute_openj9.py: layout 2D
local por cluster con force-directed (spring) sobre el kNN COFENÉTICO (Ward sobre
MiniLM → distancia cofenética), de modo que los bugs cercanos en el árbol queden
cercanos en el grafo del cluster. Usa los embeddings ya computados de la ventana
(data/openj9_minilm_vectors.npy, 5518×384, cubre el 100% de los bugs).
"""

import sqlite3
import numpy as np
import networkx as nx
from scipy.cluster.hierarchy import linkage, cophenet

DB = "db/openj9_window.db"
VEC = "data/openj9_minilm_vectors.npy"
BIDS = "data/openj9_minilm_vectors_bug_ids.npy"
K = 8
SEED = 42

vectors = np.load(VEC)
bug_ids = np.load(BIDS).astype(int)

con = sqlite3.connect(DB)
cur = con.cursor()
cid_by_bug = {int(b): int(c) for b, c in cur.execute("SELECT bug_id, cluster_id FROM bugs")}

# Etiquetas de cluster alineadas al orden de los vectores
labels = np.array([cid_by_bug.get(int(b), -1) for b in bug_ids])
missing = int((labels < 0).sum())
assert missing == 0, f"{missing} bugs del embedding no están en la DB"

coords: dict[int, tuple[float, float]] = {}
for cid in sorted(set(labels.tolist())):
    idxs = np.where(labels == cid)[0]
    n = len(idxs)
    if n == 0:
        continue
    if n <= 2:  # demasiado pequeño para un árbol → fila
        for off in range(n):
            coords[int(bug_ids[idxs[off]])] = (float(off), 0.0)
        continue
    # distancia cofenética = la métrica del árbol (Ward sobre los vectores MiniLM)
    Z = linkage(vectors[idxs], method="ward")
    cond = cophenet(Z)
    D = np.zeros((n, n))
    iu = np.triu_indices(n, 1)
    D[iu] = cond
    D = D + D.T
    np.fill_diagonal(D, np.inf)
    kk = min(K, n - 1)
    g = nx.Graph()
    g.add_nodes_from(range(n))
    for r in range(n):
        for j in np.argsort(D[r])[:kk]:
            g.add_edge(r, int(j), weight=float(1.0 / (1.0 + D[r, int(j)])))
    # k más chico que el default (1/sqrt(n)) reduce el radio de reposo global:
    # comprime todo el layout, incluida la distancia entre subgrupos débilmente
    # conectados ("islas") que solo sienten repulsión y quedan disparadas lejos.
    pos = nx.spring_layout(g, weight="weight", seed=SEED, iterations=200, k=0.5 / n**0.5)
    for r in range(n):
        x, y = pos.get(r, (0.0, 0.0))
        coords[int(bug_ids[idxs[r]])] = (float(x), float(y))

cur.execute("DROP TABLE IF EXISTS local_coords")
cur.execute("CREATE TABLE local_coords (bug_id INTEGER PRIMARY KEY, lx REAL, ly REAL)")
cur.executemany(
    "INSERT INTO local_coords VALUES (?,?,?)",
    [(b, x, y) for b, (x, y) in coords.items()],
)
con.commit()

n_rows = cur.execute("SELECT COUNT(*) FROM local_coords").fetchone()[0]
n_clusters = len(set(labels.tolist()))
print(f"OK · local_coords escritas: {len(coords):,} bugs en {n_clusters} clusters · filas en tabla: {n_rows:,}")
con.close()
