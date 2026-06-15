"""
Enrich bugsrepo.db with per-cluster hierarchical clustering (dendrograms).

For each KMeans cluster we run agglomerative (Ward) linkage over the 100-dim
embedding of its bugs and store the resulting tree so the frontend can draw a
dendrogram whose LEAVES are bugs. No UMAP/KMeans recompute is needed.

Idempotent: skips work if the `dendrograms` table is already populated
(pass --force to rebuild).

Embedding source
----------------
EMBEDDING_SOURCE = "svd"  → TF-IDF → TruncatedSVD(100) (reuses precompute.py,
                            deterministic random_state=42). Same space that
                            produced the UMAP map, so tree proximity ≈ map proximity.

FUTURE  EMBEDDING_SOURCE = "sbert"
    Replace step 2 with sentence-transformers (e.g. all-MiniLM-L6-v2) over the
    bug `summary`, persist data/sbert_vectors.npy, and feed the SAME Ward linkage
    below. Everything downstream (per-cluster tree, endpoint, frontend) is
    unchanged — only the vectors differ. See backend/docs/EMBEDDINGS.md.
"""

import json
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import linkage

# Reuse the EXACT embedding pipeline used to build the map.
from precompute import compute_vectors  # TF-IDF → TruncatedSVD(100) → L2 normalize

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = ROOT / "db" / "bugsrepo.db"
VECTORS_PATH = DATA_DIR / "svd_vectors.npy"
VECTOR_IDS_PATH = DATA_DIR / "svd_vectors_bug_ids.npy"

EMBEDDING_SOURCE = "svd"  # see module docstring for the "sbert" alternative
LEAF_SUMMARY_LEN = 80     # truncate leaf labels to keep the payload small


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def build_flat_tree(Z: np.ndarray, bug_ids: np.ndarray, summaries: list[str]) -> dict:
    """Convert a SciPy linkage matrix into a FLAT node list (no nested recursion).

    Each node: {id, parent, height, count, [bug_id, summary]}.
    Leaves are ids 0..n-1; internal merge k creates id n+k. The frontend rebuilds
    the hierarchy with d3.stratify(). Flat form avoids deep recursion in json and
    in the browser for unbalanced trees.
    """
    n = len(bug_ids)
    nodes: list[dict] = []

    # Leaves
    for i in range(n):
        nodes.append({
            "id": i,
            "parent": None,
            "height": 0.0,
            "count": 1,
            "bug_id": int(bug_ids[i]),
            "summary": (summaries[i] or "")[:LEAF_SUMMARY_LEN],
        })

    # Internal merges (Z has n-1 rows). Set parent pointers as we go.
    parent: dict[int, int] = {}
    for k in range(Z.shape[0]):
        new_id = n + k
        left, right = int(Z[k, 0]), int(Z[k, 1])
        parent[left] = new_id
        parent[right] = new_id
        nodes.append({
            "id": new_id,
            "parent": None,
            "height": round(float(Z[k, 2]), 5),
            "count": int(Z[k, 3]),
        })

    for nd in nodes:
        p = parent.get(nd["id"])
        if p is not None:
            nd["parent"] = p

    return {"n_leaves": n, "nodes": nodes}


def main() -> None:
    force = "--force" in sys.argv
    t0 = time.time()
    log(f"=== enrich_hierarchy start (embedding={EMBEDDING_SOURCE}) ===")

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "dendrograms" in tables and not force:
        n_done = c.execute("SELECT COUNT(*) FROM dendrograms").fetchone()[0]
        if n_done > 0:
            log(f"dendrograms already populated ({n_done} rows). Use --force to rebuild. Skipping.")
            conn.close()
            return

    # ── 1. Load bugs (aligned: order defines the embedding row order) ──────────
    log("Loading bugs (bug_id, summary, cluster_id) from DB…")
    df = pd.read_sql_query("SELECT bug_id, summary, cluster_id FROM bugs", conn)
    df = df.dropna(subset=["summary"]).reset_index(drop=True)
    log(f"  {len(df):,} bugs")

    # ── 2. Embedding (reuse precompute pipeline) ───────────────────────────────
    if EMBEDDING_SOURCE == "svd":
        log("Computing embedding via precompute.compute_vectors (TF-IDF→SVD)…")
        vectors = compute_vectors(df)  # returns L2-normalized 100-dim, aligned to df rows
    else:
        raise SystemExit(f"Unsupported EMBEDDING_SOURCE={EMBEDDING_SOURCE!r}; see docstring for SBERT.")

    vectors = np.ascontiguousarray(vectors, dtype=np.float32)
    np.save(VECTORS_PATH, vectors)
    np.save(VECTOR_IDS_PATH, df["bug_id"].to_numpy())
    log(f"  Saved {VECTORS_PATH.name} {vectors.shape} and bug-id order")

    # ── 3. Per-cluster Ward linkage → flat tree ────────────────────────────────
    c.execute("DROP TABLE IF EXISTS dendrograms")
    c.execute("""
        CREATE TABLE dendrograms (
            cluster_id  INTEGER PRIMARY KEY,
            n_leaves    INTEGER,
            tree_json   TEXT
        )
    """)

    bug_ids_all = df["bug_id"].to_numpy()
    summaries_all = df["summary"].tolist()
    cluster_ids = df["cluster_id"].to_numpy()
    unique_clusters = sorted(int(x) for x in np.unique(cluster_ids))
    log(f"Building dendrograms for {len(unique_clusters)} clusters…")

    for ci, cid in enumerate(unique_clusters):
        idx = np.where(cluster_ids == cid)[0]
        m = len(idx)
        sub_ids = bug_ids_all[idx]
        sub_summaries = [summaries_all[i] for i in idx]

        if m == 1:
            tree = {"n_leaves": 1, "nodes": [{
                "id": 0, "parent": None, "height": 0.0, "count": 1,
                "bug_id": int(sub_ids[0]), "summary": (sub_summaries[0] or "")[:LEAF_SUMMARY_LEN],
            }]}
        else:
            Z = linkage(vectors[idx], method="ward")
            tree = build_flat_tree(Z, sub_ids, sub_summaries)

        c.execute(
            "INSERT INTO dendrograms (cluster_id, n_leaves, tree_json) VALUES (?,?,?)",
            (cid, m, json.dumps(tree, separators=(",", ":"))),
        )
        if ci % 10 == 0 or m > 5000:
            log(f"  [{ci + 1}/{len(unique_clusters)}] cluster {cid}: {m:,} bugs")

    # ── 4. Index for author word-cloud aggregation ─────────────────────────────
    c.execute("CREATE INDEX IF NOT EXISTS idx_bugs_creator ON bugs(creator)")

    conn.commit()
    conn.close()
    log(f"=== Done in {(time.time() - t0) / 60:.1f} min ===")


if __name__ == "__main__":
    main()
