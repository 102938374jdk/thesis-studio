"""模組 7：多角色口試委員／審稿人模擬器。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import db
from ..core.llm import get_provider
from ..deps import Con, Root
from ..services import reviewers

router = APIRouter(prefix="/api/projects/{slug}", tags=["reviews"])


class RunIn(BaseModel):
    section_id: int
    personas: list[str] = list(reviewers.PERSONAS)


class StatusIn(BaseModel):
    status: str


def _review(con, rid: int) -> dict:
    row = db.row_to_dict(con.execute("SELECT * FROM reviews WHERE id=?", (rid,)).fetchone())
    if not row:
        raise HTTPException(404, "找不到批註")
    return row


@router.get("/personas")
def personas():
    return [{"id": k, "name": n, "description": d} for k, (n, d) in reviewers.PERSONAS.items()]


@router.get("/reviews")
def list_reviews(con: Con, section_id: int | None = None, status: str | None = None):
    where, args = [], []
    for col, v in (("section_id", section_id), ("status", status)):
        if v not in (None, ""):
            where.append(f"{col}=?")
            args.append(v)
    sql = "SELECT * FROM reviews" + (f" WHERE {' AND '.join(where)}" if where else "")
    return db.all_dicts(con.execute(sql + " ORDER BY id", args))


@router.post("/reviews/run")
def run(body: RunIn, con: Con):
    section = db.row_to_dict(con.execute(
        "SELECT s.id,s.title,c.number AS chapter FROM sections s JOIN chapters c ON c.id=s.chapter_id WHERE s.id=?",
        (body.section_id,)).fetchone())
    if not section:
        raise HTTPException(404, "找不到章節")
    chosen = list(dict.fromkeys(body.personas))
    if not chosen or any(p not in reviewers.PERSONAS for p in chosen):
        raise HTTPException(400, f"請選擇審查角色（{'、'.join(reviewers.PERSONAS)}）")
    provider = get_provider()
    ids = []
    for persona in chosen:
        # 先產生全部意見（AI 失敗時整筆 rollback），再取代舊的未處理批註
        found = [(r, "rule") for r in reviewers.rule_reviews(con, section, persona)]
        if provider.is_ai:
            found += [(r, "ai") for r in reviewers.ai_reviews(con, provider, section, persona)]
        con.execute("DELETE FROM reviews WHERE section_id=? AND persona=? AND status='open'",
                    (body.section_id, persona))
        ids += [con.execute(
            "INSERT INTO reviews(persona,section_id,block_id,severity,comment,suggestion,origin) VALUES(?,?,?,?,?,?,?)",
            (persona, body.section_id, r["block_id"], r["severity"], r["comment"], r["suggestion"], origin)).lastrowid
            for r, origin in found]
    return {"provider": provider.name, "reviews": [_review(con, i) for i in ids]}


@router.patch("/reviews/{rid}")
def patch_review(rid: int, body: StatusIn, con: Con):
    _review(con, rid)
    if body.status not in ("open", "resolved", "dismissed"):
        raise HTTPException(400, "狀態只能是 open、resolved 或 dismissed")
    con.execute("UPDATE reviews SET status=? WHERE id=?", (body.status, rid))
    return _review(con, rid)


@router.delete("/reviews/{rid}")
def delete_review(rid: int, con: Con):
    _review(con, rid)
    con.execute("DELETE FROM reviews WHERE id=?", (rid,))
    return {"ok": True}


@router.post("/reviews/{rid}/apply")
def apply_review(rid: int, con: Con, root: Root):
    from ..services import writing

    r = _review(con, rid)
    if not r["suggestion"].strip():
        raise HTTPException(400, "這則批註沒有可套用的修改建議")
    return writing.propose(con, root, r["section_id"], r["block_id"], r["suggestion"])
