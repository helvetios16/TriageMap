"""
Pre-computation script — BugsRepo visualization.
Runs offline once to generate the SQLite database served by the API.

Steps:
  1. Load bug_metadata parquet
  2. TF-IDF on Summary (max 15k features)
  3. TruncatedSVD → 100-dim dense vectors (LSA)
  4. MiniBatchKMeans → 100 clusters
  5. Nearest neighbors top-5 within each cluster (cosine)
  6. UMAP → 2D layout coordinates
  7. Word count + description from bug_comments (top 30 words, first comment as description)
  8. Write everything to SQLite
"""

import ast
import re
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.cluster import MiniBatchKMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors
from sklearn.preprocessing import normalize

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = ROOT / "db" / "bugsrepo.db"

TFIDF_MAX_FEATURES = 15_000
SVD_COMPONENTS = 100
N_CLUSTERS = 100
TOP_K_NEIGHBORS = 5
TOP_WORDS_PER_BUG = 30
MIN_SIMILARITY = 0.15
MAX_DESC_LEN = 2000

NOBODY = {"nobody@mozilla.org", "nobody", ""}

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "not", "no", "nor", "so",
    "yet", "both", "either", "neither", "this", "that", "these", "those",
    "it", "its", "i", "me", "my", "we", "our", "you", "your", "he", "she",
    "they", "them", "their", "what", "which", "who", "when", "where", "how",
    "if", "as", "by", "from", "up", "out", "about", "into", "through",
    "during", "before", "after", "above", "below", "between", "each",
    "more", "also", "just", "than", "then", "now", "only", "same", "other",
    "per", "get", "use", "see", "set", "new", "one", "two", "all", "any",
    "bug", "fix", "work", "make", "add", "run",
}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def clean_summary(text: str) -> str:
    if not isinstance(text, str):
        return ""
    text = text.lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    tokens = [t for t in text.split() if len(t) >= 3 and t not in STOPWORDS]
    return " ".join(tokens)


def tokenize_comment(text: str) -> list[str]:
    if not isinstance(text, str):
        return []
    text = text.lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    return [t for t in text.split() if len(t) >= 3 and t not in STOPWORDS]


# ---------------------------------------------------------------------------
# Step 1 — Load bug metadata
# ---------------------------------------------------------------------------
def clean_keywords(kw: object) -> str | None:
    if not isinstance(kw, str) or kw.strip() in ("[]", ""):
        return None
    try:
        lst = ast.literal_eval(kw)
        return ", ".join(lst) if lst else None
    except Exception:
        return kw if kw.strip() else None


def load_bugs() -> pd.DataFrame:
    log("Step 1 — Loading bug_metadata.parquet...")
    cols = ["Bug Id", "Summary", "Product", "Component", "Priority", "Severity",
            "Status", "Resolution", "Creator", "Assigned To", "Version",
            "Creation Time", "Last Change Time", "Type", "Keywords", "Comment Count"]
    df = pd.read_parquet(DATA_DIR / "bug_metadata.parquet", columns=cols)
    df = df.rename(columns={
        "Bug Id": "bug_id", "Summary": "summary", "Product": "product",
        "Component": "component", "Priority": "priority", "Severity": "severity",
        "Status": "status", "Resolution": "resolution", "Creator": "creator",
        "Assigned To": "assigned_to", "Version": "version",
        "Creation Time": "creation_time", "Last Change Time": "last_change_time",
        "Type": "type", "Keywords": "keywords", "Comment Count": "comment_count",
    })
    df = df.dropna(subset=["summary"])
    df["bug_id"] = df["bug_id"].astype(int)
    before = len(df)
    df = df.drop_duplicates(subset=["bug_id"]).reset_index(drop=True)
    dupes = before - len(df)
    if dupes:
        log(f"  Dropped {dupes:,} duplicate bug_ids")

    df["keywords"] = df["keywords"].apply(clean_keywords)
    df["assigned_to"] = df["assigned_to"].apply(
        lambda v: None if not isinstance(v, str) or v.strip() in NOBODY else v.strip()
    )
    df["version"] = df["version"].apply(
        lambda v: None if not isinstance(v, str) or v.strip().lower() in ("unspecified", "---", "") else v.strip()
    )
    df["comment_count"] = df["comment_count"].fillna(0).astype(int)

    log(f"  {len(df):,} bugs loaded")
    return df


# ---------------------------------------------------------------------------
# Step 2+3 — TF-IDF + TruncatedSVD
# ---------------------------------------------------------------------------
def compute_vectors(bugs: pd.DataFrame) -> np.ndarray:
    log("Step 2 — Computing TF-IDF on Summary...")
    corpus = bugs["summary"].apply(clean_summary).tolist()
    vectorizer = TfidfVectorizer(max_features=TFIDF_MAX_FEATURES, min_df=2, sublinear_tf=True)
    tfidf = vectorizer.fit_transform(corpus)
    log(f"  TF-IDF shape: {tfidf.shape}")

    log(f"Step 3 — TruncatedSVD → {SVD_COMPONENTS} dims...")
    svd = TruncatedSVD(n_components=SVD_COMPONENTS, random_state=42)
    vectors = svd.fit_transform(tfidf)
    explained = svd.explained_variance_ratio_.sum()
    log(f"  Explained variance: {explained:.2%}")

    vectors = normalize(vectors)  # L2-normalize for cosine via inner product
    return vectors


# ---------------------------------------------------------------------------
# Step 4 — KMeans clustering
# ---------------------------------------------------------------------------
def cluster(vectors: np.ndarray) -> np.ndarray:
    log(f"Step 4 — MiniBatchKMeans ({N_CLUSTERS} clusters)...")
    km = MiniBatchKMeans(
        n_clusters=N_CLUSTERS, random_state=42,
        batch_size=10_000, n_init=5, max_iter=300,
    )
    labels = km.fit_predict(vectors)
    sizes = np.bincount(labels)
    log(f"  Cluster sizes — min: {sizes.min()}, max: {sizes.max()}, mean: {sizes.mean():.0f}")
    return labels


# ---------------------------------------------------------------------------
# Step 5 — Nearest neighbors within each cluster
# ---------------------------------------------------------------------------
def compute_edges(vectors: np.ndarray, labels: np.ndarray, bugs: pd.DataFrame) -> list[tuple]:
    log(f"Step 5 — Nearest neighbors (top-{TOP_K_NEIGHBORS}, within cluster)...")
    bug_ids = bugs["bug_id"].to_numpy()
    edges = []

    for cid in range(N_CLUSTERS):
        mask = labels == cid
        idxs = np.where(mask)[0]
        vecs = vectors[idxs]
        k = min(TOP_K_NEIGHBORS + 1, len(idxs))

        nn = NearestNeighbors(n_neighbors=k, metric="cosine", algorithm="brute", n_jobs=-1)
        nn.fit(vecs)
        distances, neighbors = nn.kneighbors(vecs)

        for i, (dists, nbrs) in enumerate(zip(distances, neighbors)):
            src = int(bug_ids[idxs[i]])
            for dist, j in zip(dists[1:], nbrs[1:]):
                sim = float(1 - dist)
                tgt = int(bug_ids[idxs[j]])
                if sim >= MIN_SIMILARITY and src != tgt:
                    edges.append((src, tgt, round(sim, 4)))

        if cid % 20 == 0:
            log(f"  [{cid}/{N_CLUSTERS}] edges so far: {len(edges):,}")

    log(f"  Total edges: {len(edges):,}")
    return edges


# ---------------------------------------------------------------------------
# Step 6 — UMAP 2D layout
# ---------------------------------------------------------------------------
def compute_layout(vectors: np.ndarray) -> np.ndarray:
    log("Step 6 — UMAP 2D layout (may take 10-30 min for 225K points)...")
    try:
        import umap as umap_lib
    except ImportError:
        log("  umap-learn not found — skipping layout (x=0, y=0)")
        return np.zeros((len(vectors), 2))

    reducer = umap_lib.UMAP(
        n_components=2,
        n_neighbors=15,
        min_dist=0.05,
        metric="cosine",
        random_state=42,
        low_memory=True,
        verbose=True,
    )
    coords = reducer.fit_transform(vectors)
    log("  UMAP done")
    return coords.astype(float)


# ---------------------------------------------------------------------------
# Step 7 — Word count + description from comments
# ---------------------------------------------------------------------------
def compute_wordcounts(valid_bug_ids: set) -> tuple[list[tuple], list[tuple]]:
    log("Step 7 — Loading bug_comments.parquet...")
    comments = pd.read_parquet(
        DATA_DIR / "bug_comments.parquet",
        columns=["Bug Id", "Text", "Time"],
    )
    comments = comments.rename(columns={"Bug Id": "bug_id", "Text": "text", "Time": "time"})
    comments = comments.dropna(subset=["text"])
    comments = comments[comments["bug_id"].isin(valid_bug_ids)]
    log(f"  {len(comments):,} comments to process")

    # First comment per bug = description
    first = comments.sort_values("time").groupby("bug_id").first().reset_index()
    desc_rows = [
        (str(row["text"]).strip()[:MAX_DESC_LEN], int(row["bug_id"]))
        for _, row in first.iterrows()
    ]
    log(f"  Description rows: {len(desc_rows):,}")

    log("  Computing word counts per bug...")
    wc_rows = []
    grouped = comments.groupby("bug_id")
    total = len(grouped)

    for i, (bug_id, group) in enumerate(grouped):
        freq: dict[str, int] = {}
        for text in group["text"]:
            for tok in tokenize_comment(text):
                freq[tok] = freq.get(tok, 0) + 1

        top = sorted(freq.items(), key=lambda x: -x[1])[:TOP_WORDS_PER_BUG]
        for word, count in top:
            wc_rows.append((int(bug_id), word, count))

        if i % 20_000 == 0:
            log(f"  Word count: {i:,}/{total:,}")

    log(f"  Word count rows: {len(wc_rows):,}")
    return wc_rows, desc_rows


# ---------------------------------------------------------------------------
# Step 8 — Write SQLite
# ---------------------------------------------------------------------------
def write_db(bugs: pd.DataFrame, labels: np.ndarray, coords: np.ndarray,
             edges: list[tuple], wordcount_rows: list[tuple],
             desc_rows: list[tuple]) -> None:
    log(f"Step 8 — Writing SQLite → {DB_PATH}")

    bugs = bugs.copy()
    bugs["cluster_id"] = labels.astype(int)
    bugs["x"] = coords[:, 0]
    bugs["y"] = coords[:, 1]
    bugs["description"] = None  # filled from desc_rows below

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    c.executescript("""
        DROP TABLE IF EXISTS bugs;
        DROP TABLE IF EXISTS edges;
        DROP TABLE IF EXISTS clusters;
        DROP TABLE IF EXISTS wordcounts;

        CREATE TABLE bugs (
            bug_id           INTEGER PRIMARY KEY,
            summary          TEXT,
            product          TEXT,
            component        TEXT,
            priority         TEXT,
            severity         TEXT,
            status           TEXT,
            resolution       TEXT,
            cluster_id       INTEGER,
            x                REAL,
            y                REAL,
            version          TEXT,
            creation_time    TEXT,
            last_change_time TEXT,
            type             TEXT,
            keywords         TEXT,
            comment_count    INTEGER,
            creator          TEXT,
            assigned_to      TEXT,
            description      TEXT
        );

        CREATE TABLE edges (
            bug_id_a    INTEGER,
            bug_id_b    INTEGER,
            similarity  REAL
        );

        CREATE TABLE clusters (
            cluster_id  INTEGER PRIMARY KEY,
            size        INTEGER,
            x           REAL,
            y           REAL
        );

        CREATE TABLE wordcounts (
            bug_id  INTEGER,
            word    TEXT,
            count   INTEGER
        );
    """)

    log("  Inserting bugs...")
    bug_cols = ["bug_id", "summary", "product", "component", "priority", "severity",
                "status", "resolution", "cluster_id", "x", "y",
                "version", "creation_time", "last_change_time", "type",
                "keywords", "comment_count", "creator", "assigned_to", "description"]
    bug_rows = bugs[bug_cols].values.tolist()
    c.executemany("INSERT INTO bugs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", bug_rows)

    # Patch descriptions from comments
    c.executemany("UPDATE bugs SET description=? WHERE bug_id=?", desc_rows)

    log("  Inserting edges...")
    c.executemany("INSERT INTO edges VALUES (?,?,?)", edges)

    log("  Inserting clusters...")
    cluster_rows = []
    for cid in range(N_CLUSTERS):
        mask = bugs["cluster_id"] == cid
        size = int(mask.sum())
        cx = float(bugs.loc[mask, "x"].mean())
        cy = float(bugs.loc[mask, "y"].mean())
        cluster_rows.append((cid, size, cx, cy))
    c.executemany("INSERT INTO clusters VALUES (?,?,?,?)", cluster_rows)

    log("  Inserting word counts...")
    c.executemany("INSERT INTO wordcounts VALUES (?,?,?)", wordcount_rows)

    log("  Creating indexes...")
    c.executescript("""
        CREATE INDEX idx_bugs_cluster ON bugs(cluster_id);
        CREATE INDEX idx_edges_a      ON edges(bug_id_a);
        CREATE INDEX idx_edges_b      ON edges(bug_id_b);
        CREATE INDEX idx_wc_bug       ON wordcounts(bug_id);
    """)

    conn.commit()
    conn.close()

    size_mb = DB_PATH.stat().st_size / 1_048_576
    log(f"  Done — {DB_PATH.name} ({size_mb:.1f} MB)")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> None:
    t0 = time.time()
    log("=== BugsRepo pre-computation start ===")

    bugs = load_bugs()
    vectors = compute_vectors(bugs)
    labels = cluster(vectors)
    edges = compute_edges(vectors, labels, bugs)
    coords = compute_layout(vectors)
    wordcount_rows, desc_rows = compute_wordcounts(set(bugs["bug_id"].tolist()))
    write_db(bugs, labels, coords, edges, wordcount_rows, desc_rows)

    elapsed = time.time() - t0
    log(f"=== All done in {elapsed/60:.1f} min ===")


if __name__ == "__main__":
    main()
