import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/graph", tags=["graph"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]


def _has_table(db, name):
    return db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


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


class ClusterActivity(BaseModel):
    months: list[str]
    opened: list[int]
    comments: list[int]
    assigned: list[int]
    closed: list[int]


@router.get("/cluster/{cluster_id}/activity", response_model=ClusterActivity)
def get_cluster_activity(cluster_id: int, db: DB):
    """Tendencia temporal de actividad del cluster, agrupada por mes (YYYY-MM):
    nº de comentarios, eventos 'assigned' y eventos 'closed'."""
    comments_by_month: dict[str, int] = {}
    assigned_by_month: dict[str, int] = {}
    closed_by_month: dict[str, int] = {}
    opened_by_month: dict[str, int] = {}

    if _has_table(db, "comments"):
        for m, c in db.execute(
            "SELECT substr(c.time, 1, 7) AS m, COUNT(*) AS c "
            "FROM comments c JOIN bugs b ON b.bug_id = c.bug_id "
            "WHERE b.cluster_id = ? AND c.time IS NOT NULL AND c.time != '' "
            "GROUP BY m",
            (cluster_id,),
        ).fetchall():
            if m:
                comments_by_month[m] = c

    if _has_table(db, "bug_timeline"):
        for m, kind, c in db.execute(
            "SELECT substr(t.ts, 1, 7) AS m, t.kind AS kind, COUNT(*) AS c "
            "FROM bug_timeline t JOIN bugs b ON b.bug_id = t.bug_id "
            "WHERE b.cluster_id = ? AND t.kind IN ('opened', 'assigned', 'closed') "
            "AND t.ts IS NOT NULL AND t.ts != '' "
            "GROUP BY m, kind",
            (cluster_id,),
        ).fetchall():
            if not m:
                continue
            if kind == "opened":
                opened_by_month[m] = c
            elif kind == "assigned":
                assigned_by_month[m] = c
            elif kind == "closed":
                closed_by_month[m] = c

    months = sorted(
        set(comments_by_month) | set(assigned_by_month) | set(closed_by_month) | set(opened_by_month)
    )
    return {
        "months": months,
        "opened": [opened_by_month.get(m, 0) for m in months],
        "comments": [comments_by_month.get(m, 0) for m in months],
        "assigned": [assigned_by_month.get(m, 0) for m in months],
        "closed": [closed_by_month.get(m, 0) for m in months],
    }


class CollabNode(BaseModel):
    login: str
    role: str | None
    activity: int
    closed: int


class CollabEdge(BaseModel):
    source: str
    target: str
    weight: int


class CollabHandoff(BaseModel):
    assignee: str
    closer: str
    count: int
    bugs: list[int]


class ClusterCollaboration(BaseModel):
    nodes: list[CollabNode]
    edges: list[CollabEdge]
    handoffs: list[CollabHandoff] = []


def _valid_login(login):
    return bool(login) and "[bot]" not in login


@router.get("/cluster/{cluster_id}/collaboration", response_model=ClusterCollaboration)
def get_cluster_collaboration(cluster_id: int, db: DB):
    """Red social de desarrolladores DENTRO del cluster: nodos = participantes
    (creator, comentaristas, closer, assignees), aristas = co-participación en bugs."""
    # bug_id -> set(logins participantes)
    participants: dict[int, set[str]] = {}
    # login -> nº total de participaciones (bug, tipo de aparición unificado por bug)
    activity: dict[str, int] = {}
    # login -> nº de bugs del cluster donde es closer
    closed_count: dict[str, int] = {}
    # login -> {author_assoc: count}  (para inferir role)
    role_tally: dict[str, dict[str, int]] = {}
    # bug_id -> closer / set(asignatarios) — para detectar reasignaciones (PI3:
    # el cerrador real no siempre es quien figuraba como asignatario)
    bug_closer: dict[int, str] = {}
    bug_assignees: dict[int, set[str]] = {}

    def add(bug_id, login):
        if not _valid_login(login):
            return
        participants.setdefault(bug_id, set()).add(login)

    # 1. creator de cada bug del cluster
    for bug_id, creator in db.execute(
        "SELECT bug_id, creator FROM bugs WHERE cluster_id = ?", (cluster_id,)
    ).fetchall():
        add(bug_id, creator)

    # 2. comentaristas (y tally de author_assoc para role)
    if _has_table(db, "comments"):
        for bug_id, creator, assoc in db.execute(
            "SELECT c.bug_id, c.creator, c.author_assoc "
            "FROM comments c JOIN bugs b ON b.bug_id = c.bug_id "
            "WHERE b.cluster_id = ?",
            (cluster_id,),
        ).fetchall():
            add(bug_id, creator)
            if _valid_login(creator) and assoc:
                role_tally.setdefault(creator, {})
                role_tally[creator][assoc] = role_tally[creator].get(assoc, 0) + 1

    # 3. closer
    if _has_table(db, "bug_extra"):
        for bug_id, closer in db.execute(
            "SELECT e.bug_id, e.closer "
            "FROM bug_extra e JOIN bugs b ON b.bug_id = e.bug_id "
            "WHERE b.cluster_id = ?",
            (cluster_id,),
        ).fetchall():
            add(bug_id, closer)
            if _valid_login(closer):
                closed_count[closer] = closed_count.get(closer, 0) + 1
                bug_closer[bug_id] = closer

    # 4. assignees
    if _has_table(db, "issue_assignees"):
        for bug_id, login in db.execute(
            "SELECT a.bug_id, a.login "
            "FROM issue_assignees a JOIN bugs b ON b.bug_id = a.bug_id "
            "WHERE b.cluster_id = ?",
            (cluster_id,),
        ).fetchall():
            add(bug_id, login)
            if _valid_login(login):
                bug_assignees.setdefault(bug_id, set()).add(login)

    # activity = nº de bugs en los que aparece cada login
    for logins in participants.values():
        for login in logins:
            activity[login] = activity.get(login, 0) + 1

    if not activity:
        return {"nodes": [], "edges": []}

    # limitar a TOP 80 nodos por activity
    top = sorted(activity, key=lambda l: (-activity[l], l))[:80]
    top_set = set(top)

    def role_for(login):
        tally = role_tally.get(login)
        if not tally:
            return None
        return max(tally.items(), key=lambda kv: (kv[1], kv[0]))[0]

    nodes = [
        {
            "login": login,
            "role": role_for(login),
            "activity": activity[login],
            "closed": closed_count.get(login, 0),
        }
        for login in top
    ]

    # aristas: clique por bug entre participantes del top set; omite bugs con >40 participantes
    edge_weight: dict[tuple[str, str], int] = {}
    for logins in participants.values():
        if len(logins) > 40:
            continue
        members = sorted(l for l in logins if l in top_set)
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                key = (members[i], members[j])
                edge_weight[key] = edge_weight.get(key, 0) + 1

    edges = [
        {"source": a, "target": b, "weight": w}
        for (a, b), w in edge_weight.items()
        if w >= 1
    ]

    # Reasignaciones (PI3): asignatario nominal != cerrador real, ambos en el
    # top set. Una arista dirigida por par (asignatario, cerrador), agregando
    # todos los bugs del cluster donde se repite ese mismo traspaso.
    handoff_tally: dict[tuple[str, str], list[int]] = {}
    for bug_id, assignees in bug_assignees.items():
        closer = bug_closer.get(bug_id)
        if not closer or closer not in top_set:
            continue
        for assignee in assignees:
            if assignee == closer or assignee not in top_set:
                continue
            key = (assignee, closer)
            handoff_tally.setdefault(key, []).append(bug_id)

    handoffs = [
        {"assignee": a, "closer": c, "count": len(bugs), "bugs": sorted(bugs)}
        for (a, c), bugs in handoff_tally.items()
    ]

    return {"nodes": nodes, "edges": edges, "handoffs": handoffs}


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
