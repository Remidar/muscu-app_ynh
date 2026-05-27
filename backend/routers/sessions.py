import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from database import db
from models import SessionIn

router = APIRouter()


def session_row(r):
    d = dict(r)
    d["tags"] = json.loads(d.get("tags") or "[]")
    return d


@router.get("/api/sessions")
def list_sessions(
    tag: Optional[str] = Query(None),
    limit: Optional[int] = Query(None),
    offset: int = Query(0),
):
    tag_clause = (
        "AND EXISTS ("
        "  SELECT 1 FROM json_each(s.tags)"
        "  WHERE LOWER(json_each.value) = LOWER(?)"
        ")"
        if tag
        else ""
    )
    params: list = [tag] if tag else []

    with db() as con:
        total = con.execute(
            f"SELECT COUNT(*) FROM session s WHERE 1=1 {tag_clause}",
            params,
        ).fetchone()[0]

        limit_clause = ""
        if limit is not None:
            limit_clause = f"LIMIT {int(limit)} OFFSET {int(offset)}"
        elif offset:
            limit_clause = f"LIMIT -1 OFFSET {int(offset)}"
        rows = con.execute(
            f"""
            SELECT s.*, COUNT(DISTINCT l.exercise_id) AS exercise_count
            FROM session s
            LEFT JOIN log l ON l.session_id = s.id
            WHERE 1=1 {tag_clause}
            GROUP BY s.id
            ORDER BY s.date DESC
            {limit_clause}
            """,
            params,
        ).fetchall()

    sessions = [session_row(r) for r in rows]
    return {"data": sessions, "total": total, "limit": limit, "offset": offset}


@router.get("/api/sessions/{sid}")
def get_session(sid: int):
    with db() as con:
        row = con.execute(
            """
            SELECT s.*, COUNT(DISTINCT l.exercise_id) AS exercise_count
            FROM session s
            LEFT JOIN log l ON l.session_id = s.id
            WHERE s.id = ?
            GROUP BY s.id
            """,
            (sid,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    return session_row(row)


@router.post("/api/sessions")
def create_session(s: SessionIn):
    with db() as con:
        cur = con.execute(
            "INSERT INTO session(date, notes, tags) VALUES(?,?,?)",
            (s.date, s.notes, json.dumps(s.tags)),
        )
        return {"id": cur.lastrowid, "date": s.date, "notes": s.notes, "tags": s.tags}


@router.patch("/api/sessions/{sid}")
def update_session(sid: int, s: SessionIn):
    with db() as con:
        con.execute(
            "UPDATE session SET date=?, notes=?, tags=? WHERE id=?",
            (s.date, s.notes, json.dumps(s.tags), sid),
        )
    return {"ok": True}


@router.delete("/api/sessions/{sid}")
def delete_session(sid: int):
    with db() as con:
        con.execute("DELETE FROM session WHERE id=?", (sid,))
    return {"ok": True}
