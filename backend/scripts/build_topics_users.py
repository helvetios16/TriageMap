"""
M4 — sobre el resultado de precompute_v2 (embeddings MiniLM + clustering): construye

  1. topic_tree   : árbol GLOBAL de tópicos = Ward sobre los CENTROIDES de los clusters.
  2. cluster_terms: nube por cluster con c-TF-IDF (términos distintivos, no frecuencia cruda).
  3. user_profiles: perfil de capacidad por desarrollador (distribución de tópicos + componentes
                    sobre sus bugs RESUELTOS).

Lee la DB escrita por precompute_v2 y los vectores guardados (minilm_vectors.npy).
No toca la interfaz; añade tablas nuevas a la misma DB de muestra.

Uso:
  uv run python scripts/build_topics_users.py --db db/bugsrepo_sample.db
"""
import argparse
import json
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.cluster.hierarchy import linkage
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from bench_embeddings import NEW_STOP, clean_new  # reusa la limpieza robusta

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
MIN_RESOLVED = 5
TOP_TERMS = 15


def log(m):
    print(f"[{time.strftime('%H:%M:%S')}] {m}", flush=True)


def load(db_path, vectors_prefix="minilm"):
    con = sqlite3.connect(db_path)
    bugs = pd.read_sql_query(
        "SELECT bug_id, cluster_id, component, resolution, assigned_to, summary, description "
        "FROM bugs", con)
    ids = np.load(DATA / f"{vectors_prefix}_vectors_bug_ids.npy")
    vecs = np.load(DATA / f"{vectors_prefix}_vectors.npy")
    pos = {int(b): i for i, b in enumerate(ids)}
    keep = bugs["bug_id"].map(lambda b: pos.get(int(b)))
    bugs = bugs[keep.notna()].reset_index(drop=True)
    V = normalize(vecs[keep.dropna().astype(int).to_numpy()])
    return con, bugs, V


def cluster_centroids(bugs, V):
    cids = sorted(bugs["cluster_id"].unique())
    cents, sizes = [], []
    for c in cids:
        m = (bugs["cluster_id"] == c).to_numpy()
        cents.append(V[m].mean(axis=0))
        sizes.append(int(m.sum()))
    return cids, normalize(np.array(cents)), sizes


def ctfidf_terms(bugs, clean="mozilla"):
    """c-TF-IDF: TF-IDF sobre 'documentos-cluster' (la concat. limpia de sus bugs)."""
    bugs = bugs.copy()
    if clean == "openj9":
        from text_clean import clean_join, STOP
        bugs["clean"] = [
            f"{clean_join(s)} {clean_join(d)}"
            for s, d in zip(bugs["summary"], bugs["description"].fillna(""))
        ]
        stop = list(STOP)
    else:
        bugs["clean"] = [
            f"{clean_new(s)} {clean_new(d, aggressive=True)}"
            for s, d in zip(bugs["summary"], bugs["description"].fillna(""))
        ]
        stop = list(NEW_STOP)
    docs = bugs.groupby("cluster_id")["clean"].apply(lambda x: " ".join(x))
    cids = docs.index.to_numpy()
    vec = TfidfVectorizer(stop_words=stop, min_df=1, sublinear_tf=True)
    X = vec.fit_transform(docs.to_numpy())
    vocab = np.array(vec.get_feature_names_out())
    terms = {}
    for r, c in enumerate(cids):
        row = X[r].toarray().ravel()
        top = row.argsort()[::-1][:TOP_TERMS]
        terms[int(c)] = [(vocab[i], round(float(row[i]), 4)) for i in top if row[i] > 0]
    return terms


def build_topic_tree(cids, centroids, sizes, labels):
    """Ward sobre centroides -> lista plana de nodos (hojas = clusters)."""
    n = len(cids)
    if n < 2:
        return []
    Z = linkage(centroids, method="ward")
    nodes = []
    for i, c in enumerate(cids):
        nodes.append({"id": i, "parent": None, "height": 0.0, "count": sizes[i],
                      "cluster_id": int(c), "label": labels.get(int(c), "")})
    parent = {}
    for k in range(Z.shape[0]):
        nid = n + k
        a, b = int(Z[k, 0]), int(Z[k, 1])
        parent[a] = nid; parent[b] = nid
        nodes.append({"id": nid, "parent": None, "height": round(float(Z[k, 2]), 5),
                      "count": int(Z[k, 3]), "cluster_id": None, "label": ""})
    for nd in nodes:
        nd["parent"] = parent.get(nd["id"])
    return nodes


def user_profiles(bugs, resolved_mode="fixed"):
    b = bugs.copy()
    b["assigned_to"] = b["assigned_to"].astype("string").str.strip()
    has_dev = (b["assigned_to"].notna()
               & ~b["assigned_to"].isin({"nobody@mozilla.org", "nobody", ""}))
    if resolved_mode == "any":
        # OpenJ9: el split de entrenamiento ya son issues resueltas y la etiqueta
        # `owner` (assigned_to) es quien las resolvió; no hay columna `resolution`.
        ok = has_dev.fillna(False)
    else:
        res = b["resolution"].astype("string").str.upper()
        ok = ((res == "FIXED") & has_dev).fillna(False)
    rb = b[ok.to_numpy()]
    out = []
    for dev, g in rb.groupby("assigned_to"):
        if len(g) < MIN_RESOLVED:
            continue
        topics = g["cluster_id"].value_counts(normalize=True).head(5)
        comps = g["component"].value_counts(normalize=True).head(5)
        out.append({
            "user": dev, "n_resolved": int(len(g)),
            "top_topics": json.dumps({int(k): round(float(v), 3) for k, v in topics.items()}),
            "top_components": json.dumps({str(k): round(float(v), 3) for k, v in comps.items()},
                                         ensure_ascii=False),
        })
    return sorted(out, key=lambda r: -r["n_resolved"])


LEAF_SUMMARY_LEN = 80


def build_flat_tree(Z, bug_ids, summaries):
    """Linkage de SciPy → lista plana de nodos (hojas = bugs); igual formato que el endpoint."""
    n = len(bug_ids)
    nodes = [
        {"id": i, "parent": None, "height": 0.0, "count": 1,
         "bug_id": int(bug_ids[i]), "summary": (summaries[i] or "")[:LEAF_SUMMARY_LEN]}
        for i in range(n)
    ]
    parent = {}
    for k in range(Z.shape[0]):
        nid = n + k
        a, b = int(Z[k, 0]), int(Z[k, 1])
        parent[a] = nid
        parent[b] = nid
        nodes.append({"id": nid, "parent": None, "height": round(float(Z[k, 2]), 5),
                      "count": int(Z[k, 3])})
    for nd in nodes:
        nd["parent"] = parent.get(nd["id"])
    return {"n_leaves": n, "nodes": nodes}


def build_dendrograms(con, bugs, V):
    """Dendrograma intra-cluster (Ward) sobre los MISMOS vectores MiniLM que el
    grafo/mapa → así la jerarquía de bugs es consistente con lo que se ve en el grafo."""
    c = con.cursor()
    c.execute("DROP TABLE IF EXISTS dendrograms")
    c.execute("CREATE TABLE dendrograms (cluster_id INTEGER PRIMARY KEY, n_leaves INTEGER, tree_json TEXT)")
    bug_ids = bugs["bug_id"].to_numpy()
    summaries = bugs["summary"].tolist()
    cids = bugs["cluster_id"].to_numpy()
    for cid in sorted(int(x) for x in set(cids)):
        idx = np.where(cids == cid)[0]
        sub_ids, sub_sum = bug_ids[idx], [summaries[i] for i in idx]
        if len(idx) == 1:
            tree = {"n_leaves": 1, "nodes": [{"id": 0, "parent": None, "height": 0.0,
                    "count": 1, "bug_id": int(sub_ids[0]),
                    "summary": (sub_sum[0] or "")[:LEAF_SUMMARY_LEN]}]}
        else:
            tree = build_flat_tree(linkage(V[idx], method="ward"), sub_ids, sub_sum)
        c.execute("INSERT INTO dendrograms VALUES (?,?,?)",
                  (cid, len(idx), json.dumps(tree, separators=(",", ":"))))
    con.commit()


def write(con, tree, terms, profiles):
    c = con.cursor()
    c.executescript("""
        DROP TABLE IF EXISTS topic_tree;
        DROP TABLE IF EXISTS cluster_terms;
        DROP TABLE IF EXISTS user_profiles;
        CREATE TABLE topic_tree (id INTEGER PRIMARY KEY, parent INTEGER, height REAL,
                                 count INTEGER, cluster_id INTEGER, label TEXT);
        CREATE TABLE cluster_terms (cluster_id INTEGER, word TEXT, weight REAL);
        CREATE TABLE user_profiles (user TEXT PRIMARY KEY, n_resolved INTEGER,
                                    top_topics TEXT, top_components TEXT);
    """)
    c.executemany("INSERT INTO topic_tree VALUES (?,?,?,?,?,?)",
                  [(n["id"], n["parent"], n["height"], n["count"], n["cluster_id"], n["label"])
                   for n in tree])
    c.executemany("INSERT INTO cluster_terms VALUES (?,?,?)",
                  [(cid, w, wt) for cid, lst in terms.items() for (w, wt) in lst])
    c.executemany("INSERT INTO user_profiles VALUES (?,?,?,?)",
                  [(p["user"], p["n_resolved"], p["top_topics"], p["top_components"])
                   for p in profiles])
    con.commit()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="db/bugsrepo_sample.db")
    ap.add_argument("--vectors-prefix", default="minilm",
                    help="prefijo de los .npy (def: minilm; openj9: openj9_minilm)")
    ap.add_argument("--resolved-mode", choices=["fixed", "any"], default="fixed",
                    help="qué cuenta como bug resuelto para perfiles (def: fixed; openj9: any)")
    ap.add_argument("--clean", choices=["mozilla", "openj9"], default="mozilla",
                    help="limpieza de términos c-TF-IDF (openj9: stopwords dominio + stack traces)")
    a = ap.parse_args()
    con, bugs, V = load(ROOT / a.db if not Path(a.db).is_absolute() else a.db,
                        vectors_prefix=a.vectors_prefix)
    log(f"{len(bugs):,} bugs, {bugs['cluster_id'].nunique()} clusters")

    log("c-TF-IDF por cluster...")
    terms = ctfidf_terms(bugs, clean=a.clean)
    labels = {c: (lst[0][0] if lst else "") for c, lst in terms.items()}

    log("Árbol de tópicos (Ward sobre centroides)...")
    cids, cents, sizes = cluster_centroids(bugs, V)
    tree = build_topic_tree(cids, cents, sizes, labels)

    log("Perfiles de usuario (bugs resueltos)...")
    profiles = user_profiles(bugs, resolved_mode=a.resolved_mode)

    log("Dendrogramas intra-cluster con MiniLM (consistentes con el grafo)…")
    build_dendrograms(con, bugs, V)

    write(con, tree, terms, profiles)
    log(f"OK -> topic_tree({len(tree)}), cluster_terms({sum(len(v) for v in terms.values())}), "
        f"user_profiles({len(profiles)}), dendrograms reconstruidos con MiniLM")

    # ---- reporte legible ----
    print("\n=== Etiquetas c-TF-IDF de los 6 clusters más grandes ===")
    big = sorted(cids, key=lambda c: -sizes[cids.index(c)])[:6]
    for c in big:
        ws = ", ".join(w for w, _ in terms[int(c)][:8])
        print(f"  cluster {c} (n={sizes[cids.index(c)]}): {ws}")
    print("\n=== Top 5 desarrolladores por bugs resueltos ===")
    for p in profiles[:5]:
        comps = list(json.loads(p["top_components"]).keys())[:3]
        print(f"  {p['user']}: {p['n_resolved']} resueltos | componentes: {', '.join(comps)}")
    con.close()


if __name__ == "__main__":
    main()
