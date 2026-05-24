import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/report", tags=["bugs"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]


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
    rows = db.execute(
        "SELECT id, creator, time, text FROM comments WHERE bug_id = ? ORDER BY time ASC",
        (bug_id,),
    ).fetchall()
    return [dict(r) for r in rows]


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
