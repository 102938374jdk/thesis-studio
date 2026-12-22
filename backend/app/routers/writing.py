from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import db
from ..core import grounding
from ..deps import Con, Root
from ..services import library as lib
from ..services import writing as w

router = APIRouter(prefix="/api/projects/{slug}", tags=["寫作"])


class SettingsIn(BaseModel):
    research_questions: str = ""
    operational_definitions: str = ""
    source_ids: list[int] = []
    extra_arguments: str = ""
    instruction: str = ""


class BlockIn(BaseModel):
    id: int | None = None
    type: Literal["paragraph", "heading", "quote", "list", "analysis"] = "paragraph"
    text: str = ""
    analysis_id: int | None = None


class BlocksIn(BaseModel):
    blocks: list[BlockIn]


class LockIn(BaseModel):
    locked: bool


class ProposeIn(BaseModel):
    section_id: int
    block_id: int | None = None
    instruction: str = ""


class AcceptIn(BaseModel):
    text: str | None = None


class SectionIn(BaseModel):
    chapter_id: int
    title: str = Field(min_length=1)


class TitleIn(BaseModel):
    title: str = Field(min_length=1)
    target_words: int | None = Field(None, ge=0)


class CheckIn(BaseModel):
    text: str


@router.get("/outline")
def outline(con: Con) -> list[dict[str, Any]]:
    chapters = db.all_dicts(con.execute("SELECT * FROM chapters ORDER BY number"))
    for c in chapters:
        c["sections"] = db.all_dicts(con.execute(
            "SELECT s.id,s.number,s.title,COALESCE(SUM(LENGTH(b.text)),0) AS chars,COUNT(b.id) AS blocks,COALESCE(SUM(b.locked),0) AS locked "
            "FROM sections s LEFT JOIN blocks b ON b.section_id=s.id WHERE s.chapter_id=? GROUP BY s.id ORDER BY s.number", (c["id"],)))
    return chapters


@router.patch("/chapters/{cid}")
def patch_chapter(cid: int, body: TitleIn, con: Con) -> dict[str, bool]:
    con.execute("UPDATE chapters SET title=?,target_words=COALESCE(?,target_words) WHERE id=?", (body.title, body.target_words, cid))
    return {"ok": True}


@router.post("/sections")
def add_section(body: SectionIn, con: Con) -> dict[str, Any]:
    if not con.execute("SELECT 1 FROM chapters WHERE id=?", (body.chapter_id,)).fetchone():
        raise HTTPException(404, "找不到章")
    n = con.execute("SELECT COALESCE(MAX(number),0)+1 FROM sections WHERE chapter_id=?", (body.chapter_id,)).fetchone()[0]
    sid = con.execute("INSERT INTO sections(chapter_id,number,title) VALUES(?,?,?)", (body.chapter_id, n, body.title)).lastrowid
    return w.get_section(con, sid)


@router.get("/sections")
def all_sections(con: Con) -> list[dict[str, Any]]:
    return [w.get_section(con, r[0]) for r in con.execute(
        "SELECT s.id FROM sections s JOIN chapters c ON c.id=s.chapter_id ORDER BY c.number,s.number").fetchall()]


@router.get("/sections/{sid}")
def get_section(sid: int, con: Con) -> dict[str, Any]:
    return w.get_section(con, sid)


@router.patch("/sections/{sid}")
def patch_section(sid: int, body: TitleIn, con: Con) -> dict[str, Any]:
    con.execute("UPDATE sections SET title=? WHERE id=?", (body.title, sid))
    return w.get_section(con, sid)


@router.delete("/sections/{sid}")
def delete_section(sid: int, con: Con) -> dict[str, bool]:
    s = w.get_section(con, sid)
    if s["blocks"]:
        raise HTTPException(409, "章節還有內容，請先清空再刪除")
    con.execute("DELETE FROM sections WHERE id=?", (sid,))
    for i, r in enumerate(con.execute("SELECT id FROM sections WHERE chapter_id=? ORDER BY number", (s["chapter_id"],)).fetchall(), 1):
        con.execute("UPDATE sections SET number=? WHERE id=?", (i, r["id"]))
    return {"ok": True}


@router.put("/sections/{sid}/settings")
def put_settings(sid: int, body: SettingsIn, con: Con) -> dict[str, Any]:
    w.get_section(con, sid)
    have = {r[0] for r in con.execute("SELECT id FROM sources")}
    if bad := [i for i in body.source_ids if i not in have]:
        raise HTTPException(400, "指定了不存在的文獻：" + "、".join(f"S{i}" for i in bad))
    con.execute("UPDATE sections SET settings_json=? WHERE id=?", (db.dumps(body.model_dump()), sid))
    return w.get_section(con, sid)


@router.put("/sections/{sid}/blocks")
def put_blocks(sid: int, body: BlocksIn, con: Con) -> dict[str, Any]:
    return w.save_blocks(con, sid, [b.model_dump() for b in body.blocks])


@router.patch("/blocks/{bid}/lock")
def lock_block(bid: int, body: LockIn, con: Con) -> dict[str, Any]:
    if con.execute("UPDATE blocks SET locked=? WHERE id=?", (int(body.locked), bid)).rowcount == 0:
        raise HTTPException(404, "找不到段落")
    return {"ok": True, "locked": body.locked}


@router.post("/revisions")
def propose(body: ProposeIn, con: Con, root: Root) -> dict[str, Any]:
    return w.propose(con, root, body.section_id, body.block_id, body.instruction)


@router.get("/revisions")
def list_revisions(con: Con, section_id: int, status: str = "pending") -> list[dict[str, Any]]:
    return db.all_dicts(con.execute("SELECT * FROM revisions WHERE section_id=? AND status=? ORDER BY id DESC", (section_id, status)))


@router.post("/revisions/{rid}/accept")
def accept(rid: int, body: AcceptIn, con: Con) -> dict[str, Any]:
    return w.accept(con, rid, body.text)


@router.post("/revisions/{rid}/reject")
def reject(rid: int, con: Con) -> dict[str, bool]:
    if w.get_revision(con, rid)["status"] != "pending":
        raise HTTPException(409, "這份提案已處理過")
    con.execute("UPDATE revisions SET status='rejected' WHERE id=?", (rid,))
    return {"ok": True}


@router.post("/grounding/check")
def check(body: CheckIn, con: Con) -> dict[str, Any]:
    return grounding.check(body.text, lib.all_sources(con))
