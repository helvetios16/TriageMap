"""
Comprueba la CONSISTENCIA entre las vistas jerárquicas (dendrogramas) y las
posiciones del grafo/mapa (UMAP):

  Test 1 — Árbol de clusters (Ward sobre centroides) vs mapa: si el árbol dice
           que dos clusters están cerca (LCA a baja altura), ¿lo están también
           en 2D (distancia entre centroides del mapa)?
  Test 2 — Dendrograma de bugs (intra-cluster) vs grafo: lo mismo para los bugs
           de un cluster (distancia cofenética vs distancia 2D de sus puntos).

Métrica: correlación de Spearman entre distancia cofenética y distancia 2D
(positiva ⇒ consistentes), más el acuerdo del vecino más cercano (top-1/top-3).
"""
import json
import sqlite3
import sys
from itertools import combinations

import numpy as np
from scipy.stats import spearmanr

DB = sys.argv[1] if len(sys.argv) > 1 else "db/bugsrepo_sample.db"


def ancestors_with_height(leaf, parent, height):
    """Mapa {ancestro: altura} desde la hoja hasta la raíz."""
    out = {}
    cur = leaf
    while cur is not None:
        out[cur] = height[cur]
        cur = parent.get(cur)
    return out


def cophenetic(a, b, parent, height):
    """Altura del ancestro común más bajo (LCA) entre dos hojas."""
    anc_a = ancestors_with_height(a, parent, height)
    cur = b
    while cur is not None:
        if cur in anc_a:
            return height[cur]
        cur = parent.get(cur)
    return max(height.values())  # fallback (no debería ocurrir)


def coph_and_2d(leaves, parent, height, coords):
    """Listas paralelas de (cofenética, distancia 2D) para todos los pares."""
    cph, d2d = [], []
    for a, b in combinations(leaves, 2):
        if a not in coords or b not in coords:
            continue
        cph.append(cophenetic(a, b, parent, height))
        d2d.append(float(np.hypot(coords[a][0] - coords[b][0], coords[a][1] - coords[b][1])))
    return np.array(cph), np.array(d2d)


def nn_agreement(leaves, parent, height, coords):
    """Acuerdo del vecino más cercano: ¿el más cercano por árbol coincide con el
    más cercano en 2D? (top-1 y si está en el top-3 de 2D)."""
    leaves = [l for l in leaves if l in coords]
    top1 = top3 = 0
    for a in leaves:
        others = [b for b in leaves if b != a]
        if len(others) < 3:
            continue
        by_tree = min(others, key=lambda b: cophenetic(a, b, parent, height))
        by_2d = sorted(others, key=lambda b: np.hypot(coords[a][0] - coords[b][0],
                                                       coords[a][1] - coords[b][1]))
        if by_tree == by_2d[0]:
            top1 += 1
        if by_tree in by_2d[:3]:
            top3 += 1
    n = len([a for a in leaves if len([b for b in leaves if b != a]) >= 3])
    return top1 / n, top3 / n, n


def main():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    print(f"DB: {DB}\n")

    # ── Test 1: árbol de clusters vs mapa ───────────────────────────────────
    rows = con.execute("SELECT id, parent, height, cluster_id FROM topic_tree").fetchall()
    parent = {r["id"]: r["parent"] for r in rows}
    height = {r["id"]: r["height"] for r in rows}
    leaf_node = {r["cluster_id"]: r["id"] for r in rows if r["cluster_id"] is not None}
    cl = con.execute("SELECT cluster_id, x, y FROM clusters").fetchall()
    cl_coords = {leaf_node[r["cluster_id"]]: (r["x"], r["y"])
                 for r in cl if r["cluster_id"] in leaf_node}
    leaves = list(cl_coords)

    cph, d2d = coph_and_2d(leaves, parent, height, cl_coords)
    rho, p = spearmanr(cph, d2d)
    t1, t3, n = nn_agreement(leaves, parent, height, cl_coords)
    print("== TEST 1 — Árbol de clusters (Ward/MiniLM) vs mapa (UMAP/MiniLM) ==")
    print(f"  pares: {len(cph)} | Spearman(cofenética, dist2D) = {rho:.3f} (p={p:.1e})")
    print(f"  vecino más cercano coincide: top-1 {t1:.0%} · top-3 {t3:.0%}  (n={n})\n")

    # ── Test 2: dendrograma de bugs vs grafo (varios clusters) ──────────────
    print("== TEST 2 — Dendrograma de bugs (intra-cluster) vs grafo (UMAP) ==")
    big = con.execute(
        "SELECT cluster_id, COUNT(*) c FROM bugs GROUP BY cluster_id ORDER BY c DESC LIMIT 5"
    ).fetchall()
    rhos = []
    for b in big:
        cid = b["cluster_id"]
        row = con.execute("SELECT tree_json FROM dendrograms WHERE cluster_id=?", (cid,)).fetchone()
        if not row:
            continue
        tree = json.loads(row["tree_json"])
        p_ = {n["id"]: n["parent"] for n in tree["nodes"]}
        h_ = {n["id"]: n["height"] for n in tree["nodes"]}
        leaf_by_bug = {n["bug_id"]: n["id"] for n in tree["nodes"] if n.get("bug_id") is not None}
        bug_rows = con.execute(
            f"SELECT bug_id, x, y FROM bugs WHERE cluster_id=?", (cid,)
        ).fetchall()
        coords = {leaf_by_bug[r["bug_id"]]: (r["x"], r["y"])
                  for r in bug_rows if r["bug_id"] in leaf_by_bug}
        lvs = list(coords)
        if len(lvs) > 200:  # submuestreo para no explotar en pares
            idx = np.linspace(0, len(lvs) - 1, 200).astype(int)
            lvs = [lvs[i] for i in idx]
        cph2, d2d2 = coph_and_2d(lvs, p_, h_, coords)
        if len(cph2) < 10:
            continue
        rho2, _ = spearmanr(cph2, d2d2)
        rhos.append(rho2)
        t1, t3, n = nn_agreement(lvs, p_, h_, coords)
        print(f"  cluster #{cid} (n={b['c']}, muestra={len(lvs)}): "
              f"Spearman={rho2:.3f} | NN top-1 {t1:.0%} · top-3 {t3:.0%}")
    if rhos:
        print(f"  Spearman medio: {np.mean(rhos):.3f}")
    con.close()


if __name__ == "__main__":
    main()
