import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.database import get_db

router = APIRouter(prefix="/api/wordcloud", tags=["wordcloud"])

DB = Annotated[sqlite3.Connection, Depends(get_db)]


class WordCount(BaseModel):
    word: str
    count: int


@router.get("/author/{bug_id}", response_model=list[WordCount])
def get_author_wordcloud(bug_id: int, db: DB):
    """Nube de palabras AGREGADA del autor (creator) del bug: suma las palabras
    de todos los bugs reportados por ese usuario, para 'conocer al usuario'."""
    bug = db.execute("SELECT creator FROM bugs WHERE bug_id = ?", (bug_id,)).fetchone()
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug not found")
    creator = bug["creator"]
    if not creator:
        return []

    rows = db.execute(
        "SELECT w.word, SUM(w.count) AS count FROM wordcounts w "
        "JOIN bugs b ON b.bug_id = w.bug_id "
        "WHERE b.creator = ? "
        "GROUP BY w.word ORDER BY count DESC LIMIT 30",
        (creator,),
    ).fetchall()
    return [{"word": r["word"], "count": r["count"]} for r in rows]


@router.get("/{bug_id}", response_model=list[WordCount])
def get_wordcloud(bug_id: int, db: DB):
    bug = db.execute("SELECT bug_id FROM bugs WHERE bug_id = ?", (bug_id,)).fetchone()
    if bug is None:
        raise HTTPException(status_code=404, detail="Bug not found")

    rows = db.execute(
        "SELECT word, count FROM wordcounts WHERE bug_id = ? ORDER BY count DESC",
        (bug_id,),
    ).fetchall()

    return [dict(r) for r in rows]
