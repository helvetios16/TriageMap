"""Evaluación del agrupamiento y del layout (Fase 7).

Corrige dos objeciones de la revisión:

  P8 — Validación externa con métrica AJUSTADA por azar. La NMI no lo está y se
       infla cuando hay muchos más clusters que clases (K=60 vs 16). Se añade AMI
       (adjusted mutual information). Además el silhouette se recomputa con
       coseno sobre vectores normalizados (la euclídea sobre SBERT es subóptima)
       y se hace un barrido de sensibilidad a K.

  P6 — La "coherencia local" del layout se medía sobre los mismos vecinos
       cofenéticos que el layout optimiza (circular). Aquí se usa una métrica
       INDEPENDIENTE del árbol: preservación de las vecindades del EMBEDDING
       (coseno 384-d) en el layout 2D, comparando el layout local cofenético con
       la proyección UMAP global sobre las mismas vecindades intra-cluster.

Uso:
  cd backend && uv run python -m evaluation.clustering_eval
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import (
    adjusted_mutual_info_score,
    adjusted_rand_score,
    normalized_mutual_info_score,
    silhouette_score,
)
from sklearn.preprocessing import normalize

from .config import CONFIG
from .dataset import load

SIL_SAMPLE = 5000


def _load_coords(bug_ids: np.ndarray):
    """Coords 2D locales (cofenéticas) y globales (UMAP), alineadas a bug_ids."""
    con = sqlite3.connect(str(CONFIG.paths.db))
    con.row_factory = sqlite3.Row
    loc = {int(r["bug_id"]): (r["lx"], r["ly"])
           for r in con.execute("SELECT bug_id, lx, ly FROM local_coords")}
    umap = {int(r["bug_id"]): (r["x"], r["y"])
            for r in con.execute("SELECT bug_id, x, y FROM bugs")}
    con.close()
    local = np.array([loc.get(int(i), (np.nan, np.nan)) for i in bug_ids], dtype=float)
    glob = np.array([umap.get(int(i), (np.nan, np.nan)) for i in bug_ids], dtype=float)
    return local, glob


def _external(labels, comp):
    mask = np.array([bool(c) for c in comp])
    yt, yp = comp[mask], labels[mask]
    return {
        "n": int(mask.sum()),
        "nmi": round(float(normalized_mutual_info_score(yt, yp)), 4),
        "ari": round(float(adjusted_rand_score(yt, yp)), 4),
        "ami": round(float(adjusted_mutual_info_score(yt, yp)), 4),
    }


def clustering_quality(win) -> dict:
    labels = win.cluster_id
    X = win.vectors.astype(np.float32)
    Xn = normalize(X)
    sil_euc = float(silhouette_score(X, labels, metric="euclidean",
                                     sample_size=SIL_SAMPLE, random_state=CONFIG.seed))
    sil_cos = float(silhouette_score(Xn, labels, metric="cosine",
                                     sample_size=SIL_SAMPLE, random_state=CONFIG.seed))
    return {
        "k": int(len(np.unique(labels))),
        "silhouette_euclidean_raw": round(sil_euc, 4),      # reproduce el 0.0087 del paper
        "silhouette_cosine_normalized": round(sil_cos, 4),  # métrica adecuada para SBERT
        "vs_component": _external(labels, win.component),
    }


def k_sensitivity(win, ks=(20, 40, 60, 80, 100, 120)) -> list:
    """Spherical k-means (vectores normalizados) para varios K; silhouette coseno + AMI."""
    Xn = normalize(win.vectors.astype(np.float32))
    comp = win.component
    mask = np.array([bool(c) for c in comp])
    rows = []
    for k in ks:
        km = MiniBatchKMeans(n_clusters=k, random_state=CONFIG.seed,
                             batch_size=CONFIG.clustering.batch_size,
                             n_init=CONFIG.clustering.n_init,
                             max_iter=CONFIG.clustering.max_iter)
        pred = km.fit_predict(Xn)
        sil = float(silhouette_score(Xn, pred, metric="cosine",
                                     sample_size=SIL_SAMPLE, random_state=CONFIG.seed))
        ami = float(adjusted_mutual_info_score(comp[mask], pred[mask]))
        rows.append({"k": k, "silhouette_cosine": round(sil, 4),
                     "ami_component": round(ami, 4)})
    return rows


def knn_preservation(vecs, coords, labels, k=10) -> float:
    """Fracción de los k vecinos del EMBEDDING (coseno, intra-cluster) que siguen
    entre los k vecinos en el layout 2D. Independiente del árbol cofenético."""
    Xn = normalize(vecs.astype(np.float32))
    total, acc = 0, 0.0
    for c in np.unique(labels):
        idx = np.where(labels == c)[0]
        if len(idx) < k + 1 or np.isnan(coords[idx]).any():
            continue
        V, P = Xn[idx], coords[idx]
        sim = V @ V.T
        np.fill_diagonal(sim, -np.inf)
        hd = np.argsort(-sim, axis=1)[:, :k]
        d2 = ((P[:, None, :] - P[None, :, :]) ** 2).sum(-1)
        np.fill_diagonal(d2, np.inf)
        ld = np.argsort(d2, axis=1)[:, :k]
        for r in range(len(idx)):
            acc += len(set(hd[r].tolist()) & set(ld[r].tolist())) / k
            total += 1
    return acc / total if total else 0.0


def layout_coherence(win, k=10) -> dict:
    local, glob = _load_coords(win.bug_ids)
    return {
        "metric": "knn_preservation_of_embedding_neighbors",
        "k": k,
        "note": "independiente del árbol cofenético; mayor es mejor (0..1)",
        "local_cofenetic": round(knn_preservation(win.vectors, local, win.cluster_id, k), 4),
        "umap_global": round(knn_preservation(win.vectors, glob, win.cluster_id, k), 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=str, default="evaluation/results/clustering.json")
    a = ap.parse_args()
    win = load()
    out = {
        "clustering_quality": clustering_quality(win),
        "k_sensitivity": k_sensitivity(win),
        "layout_coherence": layout_coherence(win),
    }
    outp = Path(a.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    outp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
