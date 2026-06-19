import sqlite3
from datetime import datetime
from math import exp
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/report", tags=["bugs"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]

# Recomendación de triaje (Interaction-Based Ranker, versión demo)
NOBODY = {"nobody@mozilla.org", "nobody", ""}
DECAY_LAMBDA = 0.5  # decaimiento temporal por año (e^-λt)


def _parse_day(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        return None


def _has_table(db: sqlite3.Connection, name: str) -> bool:
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


class BugDetail(BaseModel):
    bug_id: int
    summary: str
    product: str | None
    component: str | None
    priority: str | None
    severity: str | None
    status: str | None
    resolution: str | None
    cluster_id: int
    x: float
    y: float
    version: str | None = None
    creation_time: str | None = None
    last_change_time: str | None = None
    type: str | None = None
    keywords: str | None = None
    comment_count: int | None = None
    creator: str | None = None
    assigned_to: str | None = None
    description: str | None = None


class BugNeighbor(BaseModel):
    bug_id: int
    summary: str
    similarity: float


class BugComment(BaseModel):
    id: int
    creator: str | None
    time: str | None
    text: str | None


class TfidfTerm(BaseModel):
    term: str
    weight: float


class RecEvidence(BaseModel):
    bug_id: int
    summary: str
    similarity: float
    last_change_time: str | None


class RecommendedDev(BaseModel):
    developer: str
    score: float       # normalizado 0..1 (para las barras)
    raw_score: float   # score crudo (Σ similitud · decaimiento)
    fixed_count: int   # nº de bugs similares FIXED que resolvió
    evidence: list[RecEvidence]


class TriageRecommendation(BaseModel):
    bug_id: int
    considered: int    # nº de bugs similares FIXED con assignee
    candidates: list[RecommendedDev]


@router.get("/{bug_id}", response_model=BugDetail)
def get_bug(bug_id: int, db: DB):
    row = db.execute(
        "SELECT bug_id, summary, product, component, priority, severity, status, resolution, "
        "cluster_id, x, y, version, creation_time, last_change_time, type, keywords, "
        "comment_count, creator, assigned_to, description "
        "FROM bugs WHERE bug_id = ?",
        (bug_id,),
    ).fetchone()

    if row is None:
        raise HTTPException(status_code=404, detail="Bug not found")

    return dict(row)


@router.get("/{bug_id}/comments", response_model=list[BugComment])
def get_comments(bug_id: int, db: DB):
    # Datasets sin tabla de comentarios (p. ej. OpenJ9, solo título+cuerpo) → lista vacía
    if not _has_table(db, "comments"):
        return []
    rows = db.execute(
        "SELECT id, creator, time, text FROM comments WHERE bug_id = ? ORDER BY time ASC",
        (bug_id,),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/{bug_id}/features", response_model=list[TfidfTerm])
def get_features(bug_id: int, db: DB):
    """Términos TF-IDF más fuertes del bug — representación legible del vector de características."""
    if _has_table(db, "tfidf_terms"):
        rows = db.execute(
            "SELECT term, weight FROM tfidf_terms WHERE bug_id = ? ORDER BY weight DESC",
            (bug_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    # Fallback (OpenJ9): no hay tfidf_terms; usa los conteos de palabras del bug como peso
    if _has_table(db, "wordcounts"):
        rows = db.execute(
            "SELECT word AS term, count AS weight FROM wordcounts WHERE bug_id = ? "
            "ORDER BY count DESC LIMIT 30",
            (bug_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    return []


@router.get("/{bug_id}/recommend", response_model=TriageRecommendation)
def recommend(bug_id: int, db: DB, k: int = 8, max_similar: int = 60):
    """Triaje explicable (demo): de los bugs similares ya RESUELTOS (FIXED),
    rankea a quién los resolvió, ponderando por similitud y recencia (e^-λt)."""
    # Vecinos por similitud coseno (en ambas direcciones de la arista)
    rows = db.execute(
        """
        SELECT CASE WHEN bug_id_a = ? THEN bug_id_b ELSE bug_id_a END AS nbr, similarity
        FROM edges
        WHERE bug_id_a = ? OR bug_id_b = ?
        ORDER BY similarity DESC
        LIMIT ?
        """,
        (bug_id, bug_id, bug_id, max_similar),
    ).fetchall()
    if not rows:
        return {"bug_id": bug_id, "considered": 0, "candidates": []}

    sim_by_id = {r["nbr"]: r["similarity"] for r in rows}
    ids = list(sim_by_id)
    placeholders = ",".join("?" * len(ids))
    bugs = db.execute(
        f"SELECT bug_id, summary, assigned_to, resolution, last_change_time "
        f"FROM bugs WHERE bug_id IN ({placeholders})",
        ids,
    ).fetchall()

    # Bugzilla: solo FIXED. OpenJ9 (sin columna resolution, todo NULL): cualquier
    # vecino con owner cuenta, pues el split ya son issues resueltas y owner=resolutor.
    has_resolution = any((b["resolution"] or "").strip() for b in bugs)
    supporting = []
    for b in bugs:
        if has_resolution and (b["resolution"] or "").upper() != "FIXED":
            continue
        dev = (b["assigned_to"] or "").strip()
        if not dev or dev.lower() in NOBODY:
            continue
        supporting.append((dev, b["bug_id"], b["summary"], sim_by_id[b["bug_id"]], b["last_change_time"]))

    if not supporting:
        return {"bug_id": bug_id, "considered": 0, "candidates": []}

    # Referencia para el decaimiento: la actividad más reciente del conjunto
    days = [d for d in (_parse_day(s[4]) for s in supporting) if d]
    reference = max(days) if days else None

    agg: dict[str, dict] = {}
    for dev, bid, summary, sim, t in supporting:
        day = _parse_day(t)
        if reference and day:
            age_years = max(0.0, (reference - day).days / 365.25)
            weight = sim * exp(-DECAY_LAMBDA * age_years)
        else:
            weight = sim
        a = agg.setdefault(dev, {"score": 0.0, "count": 0, "evidence": []})
        a["score"] += weight
        a["count"] += 1
        a["evidence"].append(
            {"bug_id": bid, "summary": summary, "similarity": round(float(sim), 3), "last_change_time": t}
        )

    ranked = sorted(agg.items(), key=lambda kv: kv[1]["score"], reverse=True)[:k]
    top_score = ranked[0][1]["score"] or 1.0
    candidates = [
        {
            "developer": dev,
            "score": round(a["score"] / top_score, 3),
            "raw_score": round(a["score"], 4),
            "fixed_count": a["count"],
            "evidence": sorted(a["evidence"], key=lambda e: e["similarity"], reverse=True)[:5],
        }
        for dev, a in ranked
    ]

    return {"bug_id": bug_id, "considered": len(supporting), "candidates": candidates}


@router.get("/{bug_id}/neighbors", response_model=list[BugNeighbor])
def get_neighbors(bug_id: int, db: DB):
    rows = db.execute(
        """
        SELECT b.bug_id, b.summary, e.similarity
        FROM edges e
        JOIN bugs b ON b.bug_id = e.bug_id_b
        WHERE e.bug_id_a = ?
        ORDER BY e.similarity DESC
        """,
        (bug_id,),
    ).fetchall()

    return [dict(r) for r in rows]
