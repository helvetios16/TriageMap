"""Endpoints v2 — resultados del pipeline semántico (precompute_v2 + build_topics_users):
árbol global de tópicos, nube c-TF-IDF por cluster, y perfiles de capacidad de usuario.

Todas las consultas a tablas v2 están protegidas: si la DB servida no las tiene
(p. ej. la de producción antigua), devuelven 503 en vez de romper.
"""
import json
import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/topics", tags=["topics"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]

NOBODY = {"nobody@mozilla.org", "nobody", ""}


class TopicNode(BaseModel):
    id: int
    parent: int | None
    height: float
    count: int
    cluster_id: int | None
    label: str | None


class ClusterTerm(BaseModel):
    word: str
    weight: float


class ClusterDeveloper(BaseModel):
    developer: str
    fixed_count: int


class UserProfile(BaseModel):
    user: str
    n_resolved: int
    top_topics: dict[str, float]
    top_components: dict[str, float]


def _require(db: DB, table: str):
    try:
        db.execute(f"SELECT 1 FROM {table} LIMIT 1")
    except sqlite3.OperationalError:
        raise HTTPException(
            status_code=503,
            detail=f"Tabla '{table}' ausente. Corre scripts/build_topics_users.py sobre esta DB.",
        )


@router.get("/tree", response_model=list[TopicNode])
def get_topic_tree(db: DB):
    """Árbol global de tópicos: Ward sobre los centroides de los clusters.
    Hojas = clusters (con label c-TF-IDF); nodos internos = fusiones por cercanía."""
    _require(db, "topic_tree")
    rows = db.execute(
        "SELECT id, parent, height, count, cluster_id, label FROM topic_tree ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/cluster/{cluster_id}/terms", response_model=list[ClusterTerm])
def get_cluster_terms(cluster_id: int, db: DB):
    """Nube del cluster por c-TF-IDF: términos distintivos (no frecuencia cruda)."""
    _require(db, "cluster_terms")
    rows = db.execute(
        "SELECT word, weight FROM cluster_terms WHERE cluster_id = ? ORDER BY weight DESC",
        (cluster_id,),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/terms-agg", response_model=list[ClusterTerm])
def get_terms_aggregated(db: DB, clusters: str = ""):
    """Nube c-TF-IDF AGREGADA de un conjunto de clusters (una rama del árbol):
    suma los pesos de los términos de todos los clusters dados."""
    ids = [int(x) for x in clusters.split(",") if x.strip().lstrip("-").isdigit()]
    if not ids:
        return []
    _require(db, "cluster_terms")
    ph = ",".join("?" * len(ids))
    rows = db.execute(
        f"SELECT word, SUM(weight) AS weight FROM cluster_terms WHERE cluster_id IN ({ph}) "
        f"GROUP BY word ORDER BY weight DESC LIMIT 30",
        ids,
    ).fetchall()
    return [{"word": r["word"], "weight": round(r["weight"], 4)} for r in rows]


@router.get("/cluster/{cluster_id}/developers", response_model=list[ClusterDeveloper])
def get_cluster_developers(cluster_id: int, db: DB, limit: int = 10):
    """Desarrolladores que RESOLVIERON bugs de este cluster, por nº de fixes.
    Responde la pregunta '¿quién sabe de este tema?'.
    Bugzilla: exige resolution=FIXED. OpenJ9 (sin columna resolution, todo NULL):
    cuenta cualquier owner del cluster, pues el split ya son issues resueltas."""
    has_res = db.execute(
        "SELECT 1 FROM bugs WHERE resolution IS NOT NULL AND TRIM(resolution) != '' LIMIT 1"
    ).fetchone() is not None
    res_filter = "UPPER(COALESCE(resolution,'')) = 'FIXED' AND " if has_res else ""
    rows = db.execute(
        f"SELECT assigned_to AS developer, COUNT(*) AS fixed_count FROM bugs "
        f"WHERE cluster_id = ? AND {res_filter}"
        f"assigned_to IS NOT NULL AND TRIM(assigned_to) NOT IN ('nobody@mozilla.org','nobody','') "
        f"GROUP BY assigned_to ORDER BY fixed_count DESC LIMIT ?",
        (cluster_id, limit),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/developers", response_model=list[UserProfile])
def get_developers(db: DB, limit: int = 50):
    """Perfiles de capacidad: top desarrolladores por bugs resueltos, con su
    distribución de tópicos y de componentes (de qué es capaz cada quién)."""
    _require(db, "user_profiles")
    rows = db.execute(
        "SELECT user, n_resolved, top_topics, top_components FROM user_profiles "
        "ORDER BY n_resolved DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [
        {
            "user": r["user"],
            "n_resolved": r["n_resolved"],
            "top_topics": json.loads(r["top_topics"]),
            "top_components": json.loads(r["top_components"]),
        }
        for r in rows
    ]
