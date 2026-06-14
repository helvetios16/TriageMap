"""
Enrich existing bugsrepo.db with extra metadata fields and bug descriptions.
Fast migration — no UMAP/KMeans recompute needed.

New columns added to bugs table:
  version, creation_time, last_change_time, type, keywords,
  comment_count, creator, assigned_to, description
"""

import ast
import sqlite3
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = ROOT / "db" / "bugsrepo.db"

MAX_DESC_LEN = 2000
MAX_COMMENT_LEN = 500
MAX_COMMENTS_PER_BUG = 50

# TF-IDF feature vector (human-readable terms) — same params as precompute.py
TFIDF_MAX_FEATURES = 15_000
TOP_TFIDF_TERMS = 15

NOBODY = {"nobody@mozilla.org", "nobody", ""}


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def clean_keywords(kw: object) -> str | None:
    if not isinstance(kw, str) or kw.strip() in ("[]", ""):
        return None
    try:
        lst = ast.literal_eval(kw)
        return ", ".join(lst) if lst else None
    except Exception:
        return kw if kw.strip() else None


def clean_assigned(val: object) -> str | None:
    if not isinstance(val, str):
        return None
    val = val.strip()
    return None if val in NOBODY else val


def clean_version(val: object) -> str | None:
    if not isinstance(val, str):
        return None
    val = val.strip()
    return None if val.lower() in ("unspecified", "---", "") else val


def main() -> None:
    t0 = time.time()
    log("=== enrich_db start ===")

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()

    # ── Add new columns (idempotent) ──────────────────────────────────────────
    new_cols = [
        ("version",          "TEXT"),
        ("creation_time",    "TEXT"),
        ("last_change_time", "TEXT"),
        ("type",             "TEXT"),
        ("keywords",         "TEXT"),
        ("comment_count",    "INTEGER"),
        ("creator",          "TEXT"),
        ("assigned_to",      "TEXT"),
        ("description",      "TEXT"),
    ]
    existing = {row[1] for row in c.execute("PRAGMA table_info(bugs)").fetchall()}
    for col_name, col_type in new_cols:
        if col_name not in existing:
            c.execute(f"ALTER TABLE bugs ADD COLUMN {col_name} {col_type}")
            log(f"  Added column: {col_name}")
        else:
            log(f"  Column already exists (skipping): {col_name}")

    db_bug_ids: set[int] = {row[0] for row in c.execute("SELECT bug_id FROM bugs").fetchall()}
    log(f"Bugs in DB: {len(db_bug_ids):,}")

    # ── Metadata ──────────────────────────────────────────────────────────────
    log("Loading bug_metadata.parquet…")
    meta_cols = ["Bug Id", "Creator", "Assigned To", "Version",
                 "Creation Time", "Last Change Time", "Type", "Keywords", "Comment Count"]
    meta = pd.read_parquet(DATA_DIR / "bug_metadata.parquet", columns=meta_cols)
    meta = meta.rename(columns={
        "Bug Id": "bug_id", "Creator": "creator", "Assigned To": "assigned_to",
        "Version": "version", "Creation Time": "creation_time",
        "Last Change Time": "last_change_time", "Type": "type",
        "Keywords": "keywords", "Comment Count": "comment_count",
    })
    meta["bug_id"] = meta["bug_id"].astype(int)
    meta = meta[meta["bug_id"].isin(db_bug_ids)].copy()

    meta["keywords"]     = meta["keywords"].apply(clean_keywords)
    meta["assigned_to"]  = meta["assigned_to"].apply(clean_assigned)
    meta["version"]      = meta["version"].apply(clean_version)
    meta["comment_count"] = meta["comment_count"].fillna(0).astype(int)
    meta["creator"]      = meta["creator"].where(meta["creator"].notna(), None)
    meta["type"]         = meta["type"].where(meta["type"].notna(), None)

    log(f"Updating metadata for {len(meta):,} bugs…")
    rows = meta[["creator", "assigned_to", "version", "creation_time",
                 "last_change_time", "type", "keywords", "comment_count", "bug_id"]].values.tolist()
    c.executemany(
        "UPDATE bugs SET creator=?, assigned_to=?, version=?, creation_time=?, "
        "last_change_time=?, type=?, keywords=?, comment_count=? WHERE bug_id=?",
        rows,
    )
    log("  Metadata updated")

    # ── Descriptions (first comment per bug) ──────────────────────────────────
    log("Loading bug_comments.parquet for descriptions…")
    cdf = pd.read_parquet(DATA_DIR / "bug_comments.parquet", columns=["Bug Id", "Text", "Time"])
    cdf = cdf.rename(columns={"Bug Id": "bug_id", "Text": "text", "Time": "time"})
    cdf = cdf.dropna(subset=["text"])
    cdf = cdf[cdf["bug_id"].isin(db_bug_ids)]

    first = cdf.sort_values("time").groupby("bug_id").first().reset_index()
    first["text"] = first["text"].str.strip().str[:MAX_DESC_LEN]

    log(f"Updating descriptions for {len(first):,} bugs…")
    desc_rows = [(row["text"], int(row["bug_id"])) for _, row in first.iterrows()]
    c.executemany("UPDATE bugs SET description=? WHERE bug_id=?", desc_rows)
    log("  Descriptions updated")

    # ── Comments table ────────────────────────────────────────────────────────
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "comments" in tables:
        log("comments table already exists — skipping")
    else:
        log("Creating comments table…")
        c.execute("""
            CREATE TABLE comments (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                bug_id   INTEGER NOT NULL,
                creator  TEXT,
                time     TEXT,
                text     TEXT
            )
        """)

        log("Loading bug_comments.parquet for comments table…")
        cdf2 = pd.read_parquet(
            DATA_DIR / "bug_comments.parquet",
            columns=["Bug Id", "Creator", "Time", "Text"],
        )
        cdf2 = cdf2.rename(columns={"Bug Id": "bug_id", "Creator": "creator",
                                     "Time": "time", "Text": "text"})
        cdf2 = cdf2.dropna(subset=["text"])
        cdf2 = cdf2[cdf2["bug_id"].isin(db_bug_ids)]
        cdf2["text"] = cdf2["text"].str.strip().str[:MAX_COMMENT_LEN]
        cdf2 = cdf2.sort_values("time")

        # Keep top MAX_COMMENTS_PER_BUG per bug
        cdf2 = cdf2.groupby("bug_id").head(MAX_COMMENTS_PER_BUG).reset_index(drop=True)
        log(f"  Inserting {len(cdf2):,} comments…")

        comment_rows = cdf2[["bug_id", "creator", "time", "text"]].values.tolist()
        c.executemany("INSERT INTO comments (bug_id, creator, time, text) VALUES (?,?,?,?)", comment_rows)

        c.execute("CREATE INDEX idx_comments_bug ON comments(bug_id)")
        log("  Comments table ready")

        # Keep bugs.comment_count in sync with actual comments in db
        log("Synchronizing bugs.comment_count with comments table counts...")
        c.execute("""
            UPDATE bugs 
            SET comment_count = (
                SELECT COUNT(*) 
                FROM comments 
                WHERE comments.bug_id = bugs.bug_id
            )
        """)
        log("  Comment counts synchronized")

    # ── TF-IDF terms (feature vector, human-readable) ─────────────────────────
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "tfidf_terms" in tables:
        log("tfidf_terms table already exists — skipping")
    else:
        # Reuse the exact same summary cleaning that produced the feature vectors
        from precompute import clean_summary

        log("Computing TF-IDF feature vector (same pipeline as precompute)…")
        sdf = pd.read_parquet(DATA_DIR / "bug_metadata.parquet", columns=["Bug Id", "Summary"])
        sdf = sdf.rename(columns={"Bug Id": "bug_id", "Summary": "summary"})
        sdf = sdf.dropna(subset=["summary"])
        sdf["bug_id"] = sdf["bug_id"].astype(int)
        sdf = sdf.drop_duplicates(subset=["bug_id"]).reset_index(drop=True)

        corpus = sdf["summary"].apply(clean_summary).tolist()
        vectorizer = TfidfVectorizer(max_features=TFIDF_MAX_FEATURES, min_df=2, sublinear_tf=True)
        tfidf = vectorizer.fit_transform(corpus).tocsr()
        vocab = vectorizer.get_feature_names_out()
        bug_ids = sdf["bug_id"].to_numpy()
        log(f"  TF-IDF shape: {tfidf.shape}")

        log("Creating tfidf_terms table…")
        c.execute(
            """
            CREATE TABLE tfidf_terms (
                bug_id  INTEGER NOT NULL,
                term    TEXT,
                weight  REAL
            )
            """
        )

        rows = []
        for i in range(tfidf.shape[0]):
            bid = int(bug_ids[i])
            if bid not in db_bug_ids:
                continue
            start, end = tfidf.indptr[i], tfidf.indptr[i + 1]
            if start == end:
                continue
            idx = tfidf.indices[start:end]
            data = tfidf.data[start:end]
            order = np.argsort(-data)[:TOP_TFIDF_TERMS]
            for j in order:
                rows.append((bid, str(vocab[idx[j]]), round(float(data[j]), 4)))

        log(f"  Inserting {len(rows):,} TF-IDF term rows…")
        c.executemany("INSERT INTO tfidf_terms VALUES (?,?,?)", rows)
        c.execute("CREATE INDEX idx_tfidf_bug ON tfidf_terms(bug_id)")
        log("  tfidf_terms table ready")

    conn.commit()
    conn.close()

    elapsed = time.time() - t0
    log(f"=== Done in {elapsed:.1f}s ===")


if __name__ == "__main__":
    main()
