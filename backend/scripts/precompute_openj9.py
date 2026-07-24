"""
Pre-cómputo OpenJ9 (M3) — clusters semánticos con SBERT MiniLM sobre el dataset
de Eclipse OpenJ9 (variante triager-omega: openj9_train_50.csv, 51 owners).

Reutiliza el MISMO pipeline de la visualización TriageMap (precompute.py):
clustering MiniBatchKMeans sobre el espacio denso de 384-d, UMAP 2D para layout,
aristas de similitud intra-cluster y la misma DB SQLite (bugs/edges/clusters/
wordcounts), de modo que el frontend lo consume sin cambios.

La única diferencia con precompute_v2.py es la FUENTE: en vez de los parquet de
Mozilla Bugzilla (bug_id/summary/comments), carga el CSV de OpenJ9 y mapea su
esquema (issue_number/issue_title/issue_body/owner/component) al de la DB:
  bug_id      <- issue_number
  summary     <- issue_title
  description <- issue_body
  assigned_to <- owner            (el developer que resolvió = etiqueta del triaje)
  product     <- "OpenJ9"
  component   <- component
  (priority/severity/status/... no existen en OpenJ9 -> NULL)

El texto que se embebe es "title. body"[:1000] (mismo estilo MiniLM del benchmark).

Uso (en omen, RTX 5060):
  uv run --with sentence-transformers --with torch \
      python scripts/precompute_openj9.py \
      --csv data/openj9_train_50.csv --k 50 --out db/openj9_train50.db
"""
import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

import precompute as pc  # helpers + constantes (DATA_DIR, DB_PATH, N_CLUSTERS, ...)
from precompute_v2 import embed_sbert, _tag, MODEL_NAME, MAX_TEXT_LEN
from text_clean import tokens as clean_tokens  # limpieza para nubes + BM25


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def load_openj9(csv_path: Path) -> pd.DataFrame:
    """Carga el CSV OpenJ9 y lo mapea al esquema de la DB de TriageMap."""
    log(f"Paso 1 — Cargando {csv_path} ...")
    df = pd.read_csv(csv_path)
    needed = {"issue_number", "issue_title", "issue_body", "owner", "component"}
    missing = needed - set(df.columns)
    if missing:
        raise SystemExit(f"Faltan columnas en el CSV: {missing}")

    df = df.dropna(subset=["issue_title"]).copy()
    df["bug_id"] = df["issue_number"].astype(int)
    df = df.drop_duplicates(subset=["bug_id"]).reset_index(drop=True)

    def _clean(v):
        return v.strip() if isinstance(v, str) and v.strip() else None

    def _col(name):
        # mapea una columna opcional del CSV (limpia) o None si no existe
        return df[name].apply(_clean) if name in df.columns else None

    out = pd.DataFrame({
        "bug_id": df["bug_id"],
        "summary": df["issue_title"].astype(str),
        "product": "OpenJ9",
        "component": _col("component"),
        "priority": None,
        "severity": None,
        "status": _col("issue_state"),   # closed/open (solo en el CSV completo)
        "resolution": None,
        "version": None,
        "creation_time": None,
        "last_change_time": None,
        "type": None,
        "keywords": _col("labels"),       # etiquetas GitHub -> keywords
        "comment_count": 0,
        "creator": _col("creator"),       # autor del issue -> habilita nube del autor
        "assigned_to": _col("owner"),     # quien resolvió = etiqueta de triaje (puede faltar)
        "_body": df["issue_body"].apply(lambda v: v if isinstance(v, str) else ""),
    })
    n_owner = int(out["assigned_to"].notna().sum())
    log(f"  {len(out):,} issues | {out['assigned_to'].nunique()} owners "
        f"({n_owner:,} con owner) | {out['component'].nunique()} components | "
        f"creator={'sí' if out['creator'].notna().any() else 'no'}")
    return out


def build_texts(bugs: pd.DataFrame) -> list[str]:
    """'título. cuerpo' truncado a 1000 chars — mismo estilo de entrada MiniLM."""
    out = []
    for s, d in zip(bugs["summary"].to_numpy(), bugs["_body"].to_numpy()):
        s = s if isinstance(s, str) else ""
        d = d if isinstance(d, str) else ""
        out.append(f"{s}. {d}"[:MAX_TEXT_LEN])
    return out


def build_wordcounts(bugs: pd.DataFrame) -> tuple[list[tuple], list[tuple]]:
    """Word counts (top-30) y descripción por issue, a partir de título + cuerpo."""
    log("Paso 7 — Word counts + descripción (desde título+cuerpo)...")
    wc_rows, desc_rows = [], []
    for bid, summary, body in zip(bugs["bug_id"].to_numpy(),
                                  bugs["summary"].to_numpy(),
                                  bugs["_body"].to_numpy()):
        bid = int(bid)
        body = body if isinstance(body, str) else ""
        desc_rows.append((body.strip()[:pc.MAX_DESC_LEN], bid))

        freq: dict[str, int] = {}
        for tok in clean_tokens(f"{summary}. {body}"):  # limpieza dominio + stack traces
            freq[tok] = freq.get(tok, 0) + 1
        top = sorted(freq.items(), key=lambda x: -x[1])[:pc.TOP_WORDS_PER_BUG]
        for word, count in top:
            wc_rows.append((bid, word, count))
    log(f"  desc rows: {len(desc_rows):,} | wordcount rows: {len(wc_rows):,}")
    return wc_rows, desc_rows


def compute_hybrid_edges(vectors, labels, bugs, bm25_texts,
                         top_k=None, min_sim=None, rrf_k=60):
    """Aristas intra-cluster por fusión RRF de MiniLM (coseno) + BM25 (léxico).

    El denso (MiniLM) da relación semántica; BM25 aporta coincidencia de términos
    exactos (APIs, nombres de test, símbolos) que el embedding difumina. Se fusiona
    el RANKING de ambos con Reciprocal Rank Fusion y se toman los top-k vecinos.
    La 'similarity' guardada es el coseno (interpretable); el vecino se elige por RRF.
    """
    from rank_bm25 import BM25Okapi
    top_k = top_k or pc.TOP_K_NEIGHBORS
    min_sim = pc.MIN_SIMILARITY if min_sim is None else min_sim
    log(f"Paso 5 — Aristas híbridas MiniLM+BM25 (RRF, top-{top_k}) intra-cluster...")
    bug_ids = bugs["bug_id"].to_numpy()
    edges = []
    for cid in range(pc.N_CLUSTERS):
        idxs = np.where(labels == cid)[0]
        n = len(idxs)
        if n < 2:
            continue
        vecs = vectors[idxs]
        cos = vecs @ vecs.T                       # vectores L2-normalizados -> coseno
        corpus = [clean_tokens(bm25_texts[i]) for i in idxs]
        bm = BM25Okapi(corpus) if any(corpus) else None
        for r in range(n):
            d = cos[r].copy(); d[r] = -2.0
            d_order = np.argsort(-d)
            d_rank = np.empty(n); d_rank[d_order] = np.arange(n)
            if bm is not None and corpus[r]:
                b = bm.get_scores(corpus[r]).astype(float); b[r] = -2.0
                b_order = np.argsort(-b)
                b_rank = np.empty(n); b_rank[b_order] = np.arange(n)
                fused = 1.0 / (rrf_k + d_rank + 1) + 1.0 / (rrf_k + b_rank + 1)
            else:
                fused = 1.0 / (rrf_k + d_rank + 1)
            fused[r] = -1.0
            src = int(bug_ids[idxs[r]])
            for j in np.argsort(-fused)[:top_k]:
                sim = float(cos[r, j])
                if j != r and sim >= min_sim:
                    edges.append((src, int(bug_ids[idxs[j]]), round(sim, 4)))
        if cid % 20 == 0:
            log(f"  [{cid}/{pc.N_CLUSTERS}] aristas: {len(edges):,}")
    log(f"  Total aristas: {len(edges):,}")
    return edges


def compute_local_layout(vectors, labels, bugs, k=8, seed=42):
    """Layout 2D LOCAL por cluster: force-directed (spring) sobre el kNN COFENÉTICO.

    Usa la MISMA distancia que el dendrograma (Ward sobre MiniLM → distancia
    cofenética), de modo que los bugs cercanos en el árbol quedan cercanos en el
    grafo (validado: ratio vecinos/todos ≈0.04 vs 0.70 con UMAP global). NO usa BM25
    (desalinearía respecto al árbol) ni UMAP. Devuelve {bug_id: (lx, ly)}.
    """
    import networkx as nx
    from scipy.cluster.hierarchy import linkage, cophenet
    log(f"Paso 6b — Layout local force-directed (kNN cofenético Ward, k={k}) por cluster...")
    bug_ids = bugs["bug_id"].to_numpy()
    coords: dict[int, tuple[float, float]] = {}
    for cid in range(pc.N_CLUSTERS):
        idxs = np.where(labels == cid)[0]
        n = len(idxs)
        if n == 0:
            continue
        if n <= 2:
            for off, r in enumerate(idxs):
                coords[int(bug_ids[idxs[off]])] = (float(off), 0.0)
            continue
        # distancia cofenética = la métrica del árbol (Ward sobre los vectores MiniLM)
        Z = linkage(vectors[idxs], method="ward")
        cond = cophenet(Z)
        D = np.zeros((n, n)); iu = np.triu_indices(n, 1); D[iu] = cond; D = D + D.T
        np.fill_diagonal(D, np.inf)
        kk = min(k, n - 1)
        g = nx.Graph()
        g.add_nodes_from(range(n))
        for r in range(n):
            for j in np.argsort(D[r])[:kk]:
                g.add_edge(r, int(j), weight=float(1.0 / (1.0 + D[r, int(j)])))
        # k más chico que el default (1/sqrt(n)) reduce el radio de reposo global:
        # comprime todo el layout, incluida la distancia entre subgrupos débilmente
        # conectados ("islas") que solo sienten repulsión y quedan disparadas lejos.
        pos = nx.spring_layout(g, weight="weight", seed=seed, iterations=200, k=0.5 / n**0.5)
        for r in range(n):
            x, y = pos.get(r, (0.0, 0.0))
            coords[int(bug_ids[idxs[r]])] = (float(x), float(y))
    log(f"  Coords locales: {len(coords):,}")
    return coords


def write_local_coords(db_path, coords) -> None:
    import sqlite3
    con = sqlite3.connect(db_path)
    c = con.cursor()
    c.execute("DROP TABLE IF EXISTS local_coords")
    c.execute("CREATE TABLE local_coords (bug_id INTEGER PRIMARY KEY, lx REAL, ly REAL)")
    c.executemany("INSERT INTO local_coords VALUES (?,?,?)",
                  [(b, x, y) for b, (x, y) in coords.items()])
    con.commit()
    con.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default="data/openj9_train_50.csv", help="CSV OpenJ9 de entrada")
    ap.add_argument("--k", type=int, default=50, help="nº de clusters KMeans (def: 50)")
    ap.add_argument("--batch", type=int, default=128)
    ap.add_argument("--no-umap", action="store_true", help="salta UMAP (x=y=0)")
    ap.add_argument("--out", default="db/openj9_train50.db", help="ruta DB de salida")
    ap.add_argument("--model", default=MODEL_NAME, help=f"checkpoint SBERT (def: {MODEL_NAME})")
    ap.add_argument("--reuse-vectors", action="store_true",
                    help="reutiliza los .npy cacheados si coinciden los bug_ids (no re-embebe)")
    a = ap.parse_args()
    t0 = time.time()

    # Override de constantes del pipeline base (consistente en edges/write_db/clusters)
    pc.N_CLUSTERS = a.k
    pc.DB_PATH = Path(a.out)
    csv_path = Path(a.csv)
    tag = _tag(a.model)
    vectors_path = pc.DATA_DIR / f"openj9_{tag}_vectors.npy"
    vector_ids_path = pc.DATA_DIR / f"openj9_{tag}_vectors_bug_ids.npy"
    log(f"Salida DB: {pc.DB_PATH} | k={pc.N_CLUSTERS} clusters")

    # 1) Carga + mapeo de esquema
    bugs = load_openj9(csv_path)

    # 2) Embedding semántico MiniLM (title. body) — crudo: el encoder es robusto al
    #    ruido (stack traces, etc.); la limpieza solo se aplica a nubes y BM25.
    texts = build_texts(bugs)
    cur_ids = bugs["bug_id"].to_numpy()
    vectors = None
    if a.reuse_vectors and vectors_path.exists() and vector_ids_path.exists():
        saved_ids = np.load(vector_ids_path)
        if np.array_equal(saved_ids, cur_ids):
            vectors = np.load(vectors_path)
            log(f"  Reutilizando vectores cacheados {vectors.shape} ({vectors_path.name})")
        else:
            log("  --reuse-vectors ignorado: los bug_ids cacheados no coinciden; re-embebo")
    if vectors is None:
        t_emb = time.time()
        vectors = embed_sbert(texts, a.batch, a.model)
        log(f"  Embeddings {vectors.shape} en {time.time() - t_emb:.1f}s")
        pc.DATA_DIR.mkdir(parents=True, exist_ok=True)
        np.save(vectors_path, vectors)
        np.save(vector_ids_path, cur_ids)
        log(f"  Guardado {vectors_path.name}")

    # 3) Clustering en el espacio denso de 384-d
    labels = pc.cluster(vectors)

    # 4) Layout UMAP 2D (solo el MAPA global; el grafo de cluster usa force-directed)
    coords = np.zeros((len(vectors), 2)) if a.no_umap else pc.compute_layout(vectors)

    # 5) Aristas híbridas MiniLM + BM25 (RRF) — definen los vecinos del grafo
    edges = compute_hybrid_edges(vectors, labels, bugs, texts)

    # 6) Word counts + descripción
    wc_rows, desc_rows = build_wordcounts(bugs)

    # 6b) Layout local por cluster (force-directed sobre kNN MiniLM, consistente con el árbol)
    local = compute_local_layout(vectors, labels, bugs)

    # 7) Escribir DB (mismo esquema que precompute.py) — _body no es columna de la DB
    pc.write_db(bugs.drop(columns=["_body"]), labels, coords, edges, wc_rows, desc_rows)
    write_local_coords(pc.DB_PATH, local)
    log(f"=== precompute_openj9 listo en {(time.time() - t0) / 60:.1f} min ===")


if __name__ == "__main__":
    main()
