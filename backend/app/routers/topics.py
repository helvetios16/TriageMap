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


# ── Concentración oculta por el campo declarado ───────────────────────────────
# Un tema puede depender de una sola persona sin que el subsistema que lo
# contiene lo delate: el mismo desarrollador que cierra la mitad del tema queda
# muy por debajo de ese umbral dentro del subsistema. La agregación por
# componente promedia esa dependencia y la borra. Estos umbrales fijan el
# criterio del diagnóstico.
MIN_CLOSES = 20        # mínimo de cierres para que el tema entre en el análisis
DOMINANCE = 0.5        # cuota a partir de la cual un cerrador domina
MAJORITY = 0.5         # pureza a partir de la cual el tema está alineado con un subsistema


class TopicConcentration(BaseModel):
    cluster_id: int
    n_closed: int              # cierres con cerrador conocido en el tema
    n_labeled: int             # incidencias del tema con componente declarado
    top_closer: str | None     # cerrador dominante del tema
    topic_share: float         # su cuota dentro del tema
    dominant_component: str | None  # subsistema mayoritario del tema
    component_share: float     # cuota del MISMO cerrador dentro de ese subsistema
    component_closes: int      # cierres totales del subsistema
    purity: float              # cuota del subsistema mayoritario en el tema
    transversal: bool          # el tema no cabe en ningún subsistema (pureza < 0.5)
    hidden: bool               # domina el tema pero no el subsistema que lo contiene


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


@router.get("/concentration", response_model=list[TopicConcentration])
def get_concentration(db: DB, only_hidden: bool = False):
    """Diagnóstico de concentración por tema, comparado con su subsistema.

    Un tema se marca cuando su cerrador dominante cierra al menos la mitad de
    las incidencias del tema y ese MISMO cerrador queda por debajo de la mitad
    dentro del subsistema mayoritario del tema. Ahí el campo declarado esconde
    una dependencia de una sola persona, porque agrega sobre un conjunto en el
    que esa persona no destaca.

    Se restringe a los temas con al menos MIN_CLOSES cierres: por debajo, la
    cuota del cerrador dominante es demasiado inestable para leerla.
    """
    has_extra = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='bug_extra'"
    ).fetchone() is not None
    if not has_extra:
        raise HTTPException(
            status_code=503,
            detail="Tabla 'bug_extra' ausente: este dataset no registra quién cerró cada incidencia.",
        )

    rows = db.execute(
        "SELECT b.cluster_id AS cid, TRIM(COALESCE(b.component,'')) AS comp, "
        "       TRIM(COALESCE(e.closer,'')) AS closer "
        "FROM bugs b LEFT JOIN bug_extra e ON e.bug_id = b.bug_id"
    ).fetchall()

    # Conteos por tema y, en paralelo, por subsistema (para el contraste).
    topics: dict[int, dict] = {}
    comp_by_dev: dict[str, dict[str, int]] = {}
    comp_total: dict[str, int] = {}
    for r in rows:
        cid, comp, closer = r["cid"], r["comp"], r["closer"]
        if closer.lower() in NOBODY or "[bot]" in closer.lower():
            closer = ""
        t = topics.setdefault(cid, {"comp": {}, "clo": {}})
        if comp:
            t["comp"][comp] = t["comp"].get(comp, 0) + 1
        if closer:
            t["clo"][closer] = t["clo"].get(closer, 0) + 1
            if comp:
                comp_by_dev.setdefault(comp, {})
                comp_by_dev[comp][closer] = comp_by_dev[comp].get(closer, 0) + 1
                comp_total[comp] = comp_total.get(comp, 0) + 1

    out: list[dict] = []
    for cid, t in sorted(topics.items()):
        n_closed = sum(t["clo"].values())
        n_labeled = sum(t["comp"].values())
        if n_closed < MIN_CLOSES or not t["clo"]:
            continue
        dev, dn = max(t["clo"].items(), key=lambda kv: kv[1])
        topic_share = dn / n_closed
        dom_comp, dom_n = (
            max(t["comp"].items(), key=lambda kv: kv[1]) if t["comp"] else (None, 0)
        )
        purity = dom_n / n_labeled if n_labeled else 0.0
        total_c = comp_total.get(dom_comp, 0) if dom_comp else 0
        comp_share = (comp_by_dev.get(dom_comp, {}).get(dev, 0) / total_c) if total_c else 0.0
        row = {
            "cluster_id": cid,
            "n_closed": n_closed,
            "n_labeled": n_labeled,
            "top_closer": dev,
            "topic_share": round(topic_share, 3),
            "dominant_component": dom_comp,
            "component_share": round(comp_share, 3),
            "component_closes": total_c,
            "purity": round(purity, 3),
            "transversal": purity < MAJORITY,
            "hidden": topic_share >= DOMINANCE and comp_share < DOMINANCE,
        }
        if only_hidden and not row["hidden"]:
            continue
        out.append(row)
    return out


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
