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
