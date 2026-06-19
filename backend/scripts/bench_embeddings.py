"""
Benchmark de representaciones sobre una MUESTRA, para alimentar la Evidencia 3 (index.tex).

No toca la interfaz ni la DB. Imprime un JSON con métricas reales:
  - limpieza vieja vs nueva, Summary vs Summary+descripción
  - varianza explicada del SVD a varias dims, sparsity de TF-IDF
  - calidad de clustering (silhouette muestreado) y alineación con Component (NMI/ARI)
  - (opcional) embedding semántico SBERT si está disponible

Uso:
  uv run python scripts/bench_embeddings.py --n 20000
  uv run --with sentence-transformers --with torch python scripts/bench_embeddings.py --n 20000 --sbert
"""
import argparse
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import MiniBatchKMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics import (
    adjusted_rand_score,
    normalized_mutual_info_score,
    silhouette_score,
)
from sklearn.preprocessing import normalize

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
SEED = 42

# ----------------------------------------------------------------------------
# Limpieza VIEJA (réplica de precompute.clean_summary)
# ----------------------------------------------------------------------------
OLD_STOP = {
    "the","a","an","and","or","but","in","on","at","to","for","of","with","is","are",
    "was","were","be","been","being","have","has","had","do","does","did","will","would",
    "could","should","may","might","shall","can","not","no","nor","so","yet","both","either",
    "neither","this","that","these","those","it","its","i","me","my","we","our","you","your",
    "he","she","they","them","their","what","which","who","when","where","how","if","as","by",
    "from","up","out","about","into","through","during","before","after","above","below",
    "between","each","more","also","just","than","then","now","only","same","other","per","get",
    "use","see","set","new","one","two","all","any","bug","fix","work","make","add","run",
}


def clean_old(text: str) -> str:
    if not isinstance(text, str):
        return ""
    text = text.lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    return " ".join(t for t in text.split() if len(t) >= 3 and t not in OLD_STOP)


# ----------------------------------------------------------------------------
# Limpieza NUEVA (plan v2)
# ----------------------------------------------------------------------------
URL_RE = re.compile(r"https?://\S+|www\.\S+")
EMAIL_RE = re.compile(r"\S+@\S+")
PATH_RE = re.compile(r"\S+/\S+|\S+\.(?:cpp|h|hpp|js|jsx|ts|py|java|xml|html|json|log|rs|cc|mm)\b")
HEX_RE = re.compile(r"\b(?:0x)?[0-9a-f]{6,}\b")

# Patrones de línea-ruido (stack traces / logs / código / citas)
LINE_NOISE = re.compile(
    r"^\s*(>|#\d+\s|at\s+\S+\(|\w+\.\w+:\d+|\d{2}:\d{2}:\d{2}|"
    r"(debug|info|warn|warning|error|trace)\b)",
    re.IGNORECASE,
)

DOMAIN_STOP = {
    "http","https","www","com","org","net","html","url","mozilla","gecko","firefox",
    "bugzilla","treeherder","taskcluster","mozreview","reviewboard","wpt","try","patch",
    "attachment","comment","reply","wrote","bug","bugs","fix","fixed","issue",
}
VOWELS = set("aeiou")
NEW_STOP = set(ENGLISH_STOP_WORDS) | DOMAIN_STOP


def _line_is_noise(line: str) -> bool:
    if LINE_NOISE.match(line):
        return True
    if not line.strip():
        return False
    nonalpha = sum(1 for c in line if not (c.isalpha() or c.isspace()))
    return nonalpha / max(len(line), 1) > 0.40  # línea "no-prosa"


def clean_new(text: str, aggressive: bool = False) -> str:
    if not isinstance(text, str):
        return ""
    if aggressive:
        text = "\n".join(ln for ln in text.splitlines() if not _line_is_noise(ln))
    text = URL_RE.sub(" ", text)
    text = EMAIL_RE.sub(" ", text)
    text = PATH_RE.sub(" ", text)
    text = text.lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    out = []
    for t in text.split():
        if len(t) < 4 or t in NEW_STOP:
            continue
        if not (set(t) & VOWELS):       # gibberish sin vocales
            continue
        out.append(t)
    return " ".join(out)


# ----------------------------------------------------------------------------
# Datos
# ----------------------------------------------------------------------------
def load_sample(n: int) -> pd.DataFrame:
    cols = ["Bug Id", "Summary", "Component", "Product", "Severity", "Type",
            "Assigned To", "Status", "Resolution"]
    md = pd.read_parquet(DATA / "bug_metadata.parquet", columns=cols)
    md = md.rename(columns={"Bug Id": "bug_id", "Summary": "summary",
                            "Component": "component", "Product": "product",
                            "Severity": "severity", "Type": "type",
                            "Assigned To": "assigned_to", "Status": "status",
                            "Resolution": "resolution"})
    md = md.dropna(subset=["summary"]).drop_duplicates(subset=["bug_id"])
    md["bug_id"] = md["bug_id"].astype(int)
    md = md.sample(n=min(n, len(md)), random_state=SEED).reset_index(drop=True)

    # Primer comentario (descripción) por bug del muestreo
    ids = set(md["bug_id"])
    cm = pd.read_parquet(DATA / "bug_comments.parquet", columns=["Bug Id", "Text", "Time"])
    cm = cm.rename(columns={"Bug Id": "bug_id", "Text": "text", "Time": "time"})
    cm = cm[cm["bug_id"].isin(ids)].dropna(subset=["text"])
    first = cm.sort_values("time").groupby("bug_id").first().reset_index()[["bug_id", "text"]]
    md = md.merge(first, on="bug_id", how="left")
    md["text"] = md["text"].fillna("")
    return md


# ----------------------------------------------------------------------------
# Métricas
# ----------------------------------------------------------------------------
def svd_variance(tfidf, dims):
    out = {}
    maxd = max(dims)
    svd = TruncatedSVD(n_components=min(maxd, tfidf.shape[1] - 1), random_state=SEED)
    svd.fit(tfidf)
    cum = np.cumsum(svd.explained_variance_ratio_)
    for d in dims:
        if d <= len(cum):
            out[d] = round(float(cum[d - 1]) * 100, 2)
    vectors = normalize(svd.transform(tfidf)[:, :100])
    return out, vectors


NOBODY = {"nobody@mozilla.org", "nobody", "", None}


def eval_recommender(vectors, df, *, min_bugs=5, test_frac=0.2, ks=(1, 5, 10)):
    """Métrica alineada al objetivo: predecir el desarrollador que RESOLVIÓ el bug.

    Perfil de dev = media de los embeddings de sus bugs resueltos de entrenamiento.
    Para cada bug de test se rankean los devs por similitud coseno; se reporta
    top-k accuracy y MRR. Split por desarrollador (cada dev aporta train y test).
    """
    rng = np.random.default_rng(SEED)
    resolution = df["resolution"].astype("string").str.upper()
    assignee = df["assigned_to"].astype("string").str.strip()
    resolved = ((resolution == "FIXED") & assignee.notna()
                & ~assignee.isin({"nobody@mozilla.org", "nobody", ""})
                ).fillna(False).to_numpy(dtype=bool)
    idx = np.where(resolved)[0]
    if len(idx) < 50:
        return {"error": "muy pocos bugs resueltos en la muestra", "n_resolved": int(len(idx))}

    dev = assignee.to_numpy()
    by_dev = {}
    for i in idx:
        by_dev.setdefault(dev[i], []).append(i)
    by_dev = {d: v for d, v in by_dev.items() if len(v) >= min_bugs}
    if len(by_dev) < 3:
        return {"error": "muy pocos devs con bugs suficientes", "n_devs": len(by_dev),
                "n_resolved": int(len(idx)), "min_bugs": min_bugs}

    train_idx, test_idx, test_dev = [], [], []
    devs = sorted(by_dev)
    for d in devs:
        rows = np.array(by_dev[d])
        rng.shuffle(rows)
        n_test = max(1, int(round(len(rows) * test_frac)))
        n_test = min(n_test, len(rows) - 1)  # deja >=1 para train
        test_idx.extend(rows[:n_test]); test_dev.extend([d] * n_test)
        train_idx.extend(rows[n_test:])

    # Perfil de cada dev (media normalizada de sus vectores de train)
    prof = np.zeros((len(devs), vectors.shape[1]), dtype=np.float32)
    dpos = {d: j for j, d in enumerate(devs)}
    counts = np.zeros(len(devs))
    for i in train_idx:
        j = dpos[dev[i]]; prof[j] += vectors[i]; counts[j] += 1
    prof = normalize(prof)

    T = normalize(np.asarray(vectors)[test_idx])
    sims = T @ prof.T                       # (M x D)
    order = np.argsort(-sims, axis=1)       # ranking de devs por bug de test
    true_pos = np.array([dpos[d] for d in test_dev])
    ranks = (order == true_pos[:, None]).argmax(axis=1)  # 0-based

    out = {"n_devs": len(devs), "n_test": len(test_idx),
           "n_resolved": int(len(idx)), "min_bugs": min_bugs,
           "mrr": round(float(np.mean(1.0 / (ranks + 1))), 4),
           "random_top1": round(1.0 / len(devs), 4)}
    for k in ks:
        out[f"top{k}"] = round(float(np.mean(ranks < k)), 4)
    return out


def cluster_quality(vectors, labels_true, k):
    km = MiniBatchKMeans(n_clusters=k, random_state=SEED, batch_size=2048, n_init=5)
    pred = km.fit_predict(vectors)
    sil = float(silhouette_score(vectors, pred, sample_size=min(5000, len(vectors)),
                                 random_state=SEED))
    nmi = float(normalized_mutual_info_score(labels_true, pred))
    ari = float(adjusted_rand_score(labels_true, pred))
    return {"silhouette": round(sil, 4), "nmi_component": round(nmi, 4),
            "ari_component": round(ari, 4)}


def tfidf_rep(corpus, *, new: bool):
    kw = dict(max_features=15000, min_df=2, sublinear_tf=True)
    if new:
        kw.update(stop_words=list(NEW_STOP), max_df=0.40)  # auto-stopwords por df
    t0 = time.time()
    vec = TfidfVectorizer(**kw)
    X = vec.fit_transform(corpus)
    dt = time.time() - t0
    sparsity = 1 - X.nnz / (X.shape[0] * X.shape[1])
    return X, {"shape": list(X.shape), "vocab": len(vec.vocabulary_),
               "sparsity_pct": round(sparsity * 100, 3), "fit_sec": round(dt, 2)}


def run(df, k, want_sbert):
    res = {"n": len(df), "k_clusters": k, "seed": SEED}
    comp = df["component"].fillna("NA").to_numpy()
    dims = [2, 10, 50, 100, 200, 300]

    reps = {}
    # 1) baseline: limpieza vieja, solo Summary
    reps["old_summary"] = [clean_old(s) for s in df["summary"]]
    # 2) limpieza nueva, solo Summary
    reps["new_summary"] = [clean_new(s) for s in df["summary"]]
    # 3) limpieza nueva, Summary + descripción ponderado (~2:1 por repetición)
    s_new = reps["new_summary"]
    d_new = [clean_new(t, aggressive=True) for t in df["text"]]
    reps["new_summary_desc"] = [f"{s} {s} {d}" for s, d in zip(s_new, d_new)]

    res["representations"] = {}
    for name, corpus in reps.items():
        X, info = tfidf_rep(corpus, new=name != "old_summary")
        var, vectors = svd_variance(X, dims)
        info["explained_variance_pct"] = var
        info["cluster"] = cluster_quality(vectors, comp, k)
        info["recommender"] = eval_recommender(vectors, df)
        # tokens medios por doc (cobertura de la limpieza)
        info["avg_tokens"] = round(float(np.mean([len(c.split()) for c in corpus])), 1)
        res["representations"][name] = info

    # 4) Embeddings semánticos (uno o varios modelos)
    if want_sbert:
        try:
            from sentence_transformers import SentenceTransformer
            import torch
            dev = "mps" if torch.backends.mps.is_available() else (
                "cuda" if torch.cuda.is_available() else "cpu")
            texts = [f"{s}. {d}"[:1000] for s, d in zip(df["summary"], df["text"])]
            for model_name in want_sbert:
                try:
                    model = SentenceTransformer(model_name, device=dev)
                    t0 = time.time()
                    emb = np.asarray(model.encode(
                        texts, batch_size=128, show_progress_bar=False,
                        normalize_embeddings=True))
                    dt = time.time() - t0
                    key = "sbert_" + model_name.split("/")[-1]
                    res["representations"][key] = {
                        "model": model_name, "device": dev, "dim": int(emb.shape[1]),
                        "encode_sec": round(dt, 2),
                        "cluster": cluster_quality(emb, comp, k),
                        "recommender": eval_recommender(emb, df),
                    }
                except Exception as e:
                    res.setdefault("model_errors", {})[model_name] = f"{type(e).__name__}: {e}"
        except Exception as e:
            res["sbert_error"] = f"{type(e).__name__}: {e}"
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--k", type=int, default=100)
    ap.add_argument("--sbert", action="store_true")
    ap.add_argument("--models", default="all-MiniLM-L6-v2,all-mpnet-base-v2,BAAI/bge-base-en-v1.5")
    a = ap.parse_args()
    t0 = time.time()
    df = load_sample(a.n)
    models = [m.strip() for m in a.models.split(",") if m.strip()] if a.sbert else None
    out = run(df, a.k, models)
    out["total_sec"] = round(time.time() - t0, 1)
    print(json.dumps(out, indent=2, ensure_ascii=False))
