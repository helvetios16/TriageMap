import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/graph", tags=["graph"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]


class ClusterSummary(BaseModel):
    cluster_id: int
    size: int
    x: float
    y: float


class ClusterPreviewItem(BaseModel):
    name: str
    count: int


class ClusterPreview(BaseModel):
    cluster_id: int
    top_components: list[ClusterPreviewItem]
    top_products: list[ClusterPreviewItem]
    top_words: list[str]


class WordCount(BaseModel):
    word: str
    count: int


class Node(BaseModel):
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
    keywords: str | None = None


class Edge(BaseModel):
    bug_id_a: int
    bug_id_b: int
    similarity: float


class ClusterGraph(BaseModel):
    nodes: list[Node]
    edges: list[Edge]


@router.get("/clusters", response_model=list[ClusterSummary])
def get_clusters(db: DB):
    rows = db.execute("SELECT cluster_id, size, x, y FROM clusters ORDER BY cluster_id").fetchall()
    return [dict(r) for r in rows]


@router.get("/points")
def get_points(db: DB):
    """Todos los bugs como nube de puntos (mapa semántico estilo RepoTale).
    Devuelve arrays paralelos para minimizar el payload (~196K puntos)."""
    rows = db.execute("SELECT bug_id, x, y, cluster_id FROM bugs").fetchall()
    return {
        "bug_id": [r["bug_id"] for r in rows],
        "x": [round(r["x"], 3) for r in rows],
        "y": [round(r["y"], 3) for r in rows],
        "cluster_id": [r["cluster_id"] for r in rows],
    }


@router.get("/cluster/{cluster_id}/preview", response_model=ClusterPreview)
def get_cluster_preview(cluster_id: int, db: DB):
    size_row = db.execute("SELECT size FROM clusters WHERE cluster_id = ?", (cluster_id,)).fetchone()
    if size_row is None:
        raise HTTPException(status_code=404, detail="Cluster not found")
        
    components = db.execute(
        "SELECT component, COUNT(*) as cnt FROM bugs "
        "WHERE cluster_id = ? AND component IS NOT NULL AND component != '' "
        "GROUP BY component ORDER BY cnt DESC LIMIT 5",
        (cluster_id,)
    ).fetchall()
    
    products = db.execute(
        "SELECT product, COUNT(*) as cnt FROM bugs "
        "WHERE cluster_id = ? AND product IS NOT NULL AND product != '' "
        "GROUP BY product ORDER BY cnt DESC LIMIT 5",
        (cluster_id,)
    ).fetchall()
    
    words = db.execute(
        "SELECT w.word, SUM(w.count) as total_cnt FROM wordcounts w "
        "JOIN bugs b ON b.bug_id = w.bug_id "
        "WHERE b.cluster_id = ? "
        "GROUP BY w.word "
        "ORDER BY total_cnt DESC LIMIT 10",
        (cluster_id,)
    ).fetchall()
    
    return {
        "cluster_id": cluster_id,
        "top_components": [{"name": r[0], "count": r[1]} for r in components],
        "top_products": [{"name": r[0], "count": r[1]} for r in products],
        "top_words": [r[0] for r in words]
    }


@router.get("/cluster/{cluster_id}/wordcloud", response_model=list[WordCount])
def get_cluster_wordcloud(cluster_id: int, db: DB):
    rows = db.execute(
        "SELECT w.word, SUM(w.count) as total_cnt FROM wordcounts w "
        "JOIN bugs b ON b.bug_id = w.bug_id "
        "WHERE b.cluster_id = ? "
        "GROUP BY w.word "
        "ORDER BY total_cnt DESC LIMIT 30",
        (cluster_id,)
    ).fetchall()
    return [{"word": r[0], "count": r[1]} for r in rows]


@router.get("/cluster/{cluster_id}/dendrogram")
def get_cluster_dendrogram(cluster_id: int, db: DB):
    """Árbol de clustering jerárquico (Ward) de los bugs del cluster.
    Devuelve el JSON pre-computado: {n_leaves, nodes:[{id,parent,height,count,bug_id?,summary?}]}.
    Las hojas son bugs; el frontend reconstruye la jerarquía con d3.stratify()."""
    try:
        row = db.execute(
            "SELECT tree_json FROM dendrograms WHERE cluster_id = ?", (cluster_id,)
        ).fetchone()
    except sqlite3.OperationalError:
        raise HTTPException(
            status_code=503,
            detail="Dendrograms not computed yet. Run scripts/enrich_hierarchy.py.",
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Dendrogram not found")
    return Response(content=row["tree_json"], media_type="application/json")


@router.get("/cluster/{cluster_id}", response_model=ClusterGraph)
def get_cluster(cluster_id: int, db: DB):
    # Si hay layout local por cluster (force-directed sobre kNN MiniLM, consistente
    # con el dendrograma), se usa en vez de las coords UMAP globales para la vista
    # de cluster → los bugs cercanos en el árbol quedan cercanos en el grafo.
    has_local = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='local_coords'"
    ).fetchone() is not None
    xy = ("COALESCE(lc.lx, b.x) AS x, COALESCE(lc.ly, b.y) AS y"
          if has_local else "b.x AS x, b.y AS y")
    join = "LEFT JOIN local_coords lc ON lc.bug_id = b.bug_id" if has_local else ""
    rows = db.execute(
        f"SELECT b.bug_id, b.summary, b.product, b.component, b.priority, b.severity, "
        f"b.status, b.resolution, b.cluster_id, {xy}, b.keywords "
        f"FROM bugs b {join} WHERE b.cluster_id = ?",
        (cluster_id,),
    ).fetchall()

    if not rows:
        raise HTTPException(status_code=404, detail="Cluster not found")

    nodes = [dict(r) for r in rows]
    bug_ids = [n["bug_id"] for n in nodes]

    placeholders = ",".join("?" * len(bug_ids))
    edge_rows = db.execute(
        f"SELECT bug_id_a, bug_id_b, similarity FROM edges "
        f"WHERE bug_id_a IN ({placeholders}) AND bug_id_b IN ({placeholders})",
        bug_ids + bug_ids,
    ).fetchall()

    bug_id_set = set(bug_ids)
    edges = [dict(r) for r in edge_rows if r["bug_id_a"] in bug_id_set and r["bug_id_b"] in bug_id_set]

    return {"nodes": nodes, "edges": edges}
