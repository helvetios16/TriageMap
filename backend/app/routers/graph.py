import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/graph", tags=["graph"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]


class ClusterSummary(BaseModel):
    cluster_id: int
    size: int
    x: float
    y: float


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


@router.get("/cluster/{cluster_id}", response_model=ClusterGraph)
def get_cluster(cluster_id: int, db: DB):
    rows = db.execute(
        "SELECT bug_id, summary, product, component, priority, severity, status, resolution, cluster_id, x, y "
        "FROM bugs WHERE cluster_id = ?",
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
