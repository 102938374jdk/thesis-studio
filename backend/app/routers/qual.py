"""模組 3（質性）：去識別化、逐字稿、代碼樹、編碼與引述。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import db
from ..core.llm import provider_for_sensitive
from ..deps import Con
from ..services import coding, deidentify

router = APIRouter(prefix="/api/projects/{slug}", tags=["qual"])
LEVELS = ("open", "axial", "selective")


class Term(BaseModel):
    term: str
    replacement: str = ""


class PreviewIn(BaseModel):
    text: str
    custom_terms: list[Term] = []


class TranscriptIn(BaseModel):
    title: str
    participant: str = ""
    text: str
    attributes: dict[str, Any] = {}
    deid_confirmed: bool = False


class CodeIn(BaseModel):
    name: str
    parent_id: int | None = None
    level: str = "open"
    description: str = ""
    color: str = "#0f766e"


class CodePatch(BaseModel):
    name: str | None = None
    parent_id: int | None = None
    level: str | None = None
    description: str | None = None
    color: str | None = None


class MergeIn(BaseModel):
    into_id: int


class CodingIn(BaseModel):
    transcript_id: int
    code_id: int
    start: int
    end: int
    memo: str = ""


class CodingPatch(BaseModel):
    memo: str | None = None
    code_id: int | None = None


def _one(con, table: str, row_id: int, what: str) -> dict:
    row = db.row_to_dict(con.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone())
    if not row:
        raise HTTPException(404, f"找不到{what}")
    return row


@router.post("/deidentify/preview")
def deid_preview(body: PreviewIn, con: Con):
    return deidentify.preview(body.text, [t.model_dump() for t in body.custom_terms])


@router.get("/transcripts")
def list_transcripts(con: Con):
    rows = db.all_dicts(con.execute(
        "SELECT t.*, LENGTH(t.text) AS length, (SELECT COUNT(*) FROM codings c WHERE c.transcript_id=t.id) "
        "AS coding_count FROM transcripts t ORDER BY t.id"))
    for r in rows:
        del r["text"]
    return rows


@router.post("/transcripts")
def create_transcript(body: TranscriptIn, con: Con):
    if not body.deid_confirmed:
        raise HTTPException(400, "請先完成去識別化並勾選確認，才能儲存逐字稿")
    text = body.text.replace("\r\n", "\n").replace("\r", "\n")
    if not body.title.strip() or not text.strip():
        raise HTTPException(400, "標題與逐字稿內容不可空白")
    tid = con.execute(
        "INSERT INTO transcripts(title,participant,text,deid_confirmed,attributes_json) VALUES(?,?,?,1,?)",
        (body.title.strip(), body.participant.strip(), text, db.dumps(body.attributes))).lastrowid
    return get_transcript(tid, con)


@router.get("/transcripts/{tid}")
def get_transcript(tid: int, con: Con):
    t = _one(con, "transcripts", tid, "逐字稿")
    t["codings"] = db.all_dicts(con.execute(
        'SELECT g.id,g.code_id,g.start,g."end",g.quote,g.memo,c.name AS code_name,c.color '
        'FROM codings g JOIN codes c ON c.id=g.code_id WHERE g.transcript_id=? ORDER BY g.start,g.id', (tid,)))
    return t


@router.delete("/transcripts/{tid}")
def delete_transcript(tid: int, con: Con):
    _one(con, "transcripts", tid, "逐字稿")
    con.execute("DELETE FROM transcripts WHERE id=?", (tid,))
    return {"ok": True}


@router.post("/transcripts/{tid}/suggest-codes")
def suggest_codes(tid: int, con: Con):
    text = _one(con, "transcripts", tid, "逐字稿")["text"]
    provider = provider_for_sensitive()
    if provider.is_ai:
        names = [r["name"] for r in con.execute("SELECT name FROM codes")]
        return {"provider": provider.name, "suggestions": coding.ai_suggestions(provider, text, names)}
    return {"provider": provider.name, "suggestions": coding.offline_suggestions(con, tid, text)}


@router.get("/codes")
def list_codes(con: Con):
    return db.all_dicts(con.execute(
        "SELECT c.*, (SELECT COUNT(*) FROM codings g WHERE g.code_id=c.id) AS count FROM codes c ORDER BY c.id"))


def _check_code(data: dict) -> None:
    if "name" in data and not (data["name"] or "").strip():
        raise HTTPException(400, "代碼名稱不可空白")
    if "level" in data and data["level"] not in LEVELS:
        raise HTTPException(400, "編碼層級只能是 open、axial 或 selective")


@router.post("/codes")
def create_code(body: CodeIn, con: Con):
    _check_code(body.model_dump())
    coding.check_parent(con, None, body.parent_id)
    cid = con.execute(
        "INSERT INTO codes(parent_id,name,level,description,color) VALUES(?,?,?,?,?)",
        (body.parent_id, body.name.strip(), body.level, body.description, body.color)).lastrowid
    return {**coding.get_code(con, cid), "count": 0}


@router.patch("/codes/{cid}")
def patch_code(cid: int, body: CodePatch, con: Con):
    coding.get_code(con, cid)
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k == "parent_id"}
    _check_code(data)
    if "parent_id" in data:
        coding.check_parent(con, cid, data["parent_id"])
    db.update_row(con, "codes", cid, data, {"name", "parent_id", "level", "description", "color"})
    return coding.get_code(con, cid)


@router.delete("/codes/{cid}")
def delete_code(cid: int, con: Con):
    code = coding.get_code(con, cid)
    con.execute("UPDATE codes SET parent_id=? WHERE parent_id=?", (code["parent_id"], cid))
    con.execute("DELETE FROM codes WHERE id=?", (cid,))
    return {"ok": True}


@router.post("/codes/{cid}/merge")
def merge_code(cid: int, body: MergeIn, con: Con):
    coding.merge(con, cid, body.into_id)
    return {"ok": True, "into_id": body.into_id}


@router.post("/codings")
def create_coding(body: CodingIn, con: Con):
    text = _one(con, "transcripts", body.transcript_id, "逐字稿")["text"]
    coding.get_code(con, body.code_id)
    if not 0 <= body.start < body.end <= len(text):
        raise HTTPException(400, f"編碼區間超出範圍（逐字稿長度 {len(text)}，且起點須小於終點）")
    quote = text[body.start:body.end]
    if not quote.strip():
        raise HTTPException(400, "選取範圍沒有文字")
    gid = con.execute(
        'INSERT INTO codings(transcript_id,code_id,start,"end",quote,memo) VALUES(?,?,?,?,?,?)',
        (body.transcript_id, body.code_id, body.start, body.end, quote, body.memo)).lastrowid
    return _one(con, "codings", gid, "編碼")


@router.patch("/codings/{gid}")
def patch_coding(gid: int, body: CodingPatch, con: Con):
    _one(con, "codings", gid, "編碼")
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "code_id" in data:
        coding.get_code(con, data["code_id"])
    db.update_row(con, "codings", gid, data, {"memo", "code_id"})
    return _one(con, "codings", gid, "編碼")


@router.delete("/codings/{gid}")
def delete_coding(gid: int, con: Con):
    _one(con, "codings", gid, "編碼")
    con.execute("DELETE FROM codings WHERE id=?", (gid,))
    return {"ok": True}


@router.get("/quotes")
def quotes(con: Con, code_id: int | None = None, include_children: bool = True):
    sql = ("SELECT g.id,g.quote,g.transcript_id,t.title,t.participant,g.code_id,c.name AS code_name,g.memo "
           "FROM codings g JOIN transcripts t ON t.id=g.transcript_id JOIN codes c ON c.id=g.code_id")
    args: list[int] = []
    if code_id is not None:
        coding.get_code(con, code_id)
        args = coding.subtree(con, code_id) if include_children else [code_id]
        sql += f" WHERE g.code_id IN ({','.join('?' * len(args))})"
    return db.all_dicts(con.execute(sql + " ORDER BY g.transcript_id,g.start", args))


@router.get("/code-matrix")
def code_matrix(con: Con):
    codes = db.all_dicts(con.execute("SELECT id,name FROM codes ORDER BY id"))
    ts = db.all_dicts(con.execute("SELECT id,title,participant FROM transcripts ORDER BY id"))
    n = {(r[0], r[1]): r[2] for r in con.execute(
        "SELECT code_id,transcript_id,COUNT(*) FROM codings GROUP BY code_id,transcript_id")}
    return {"codes": codes, "transcripts": ts,
            "matrix": [[n.get((c["id"], t["id"]), 0) for t in ts] for c in codes]}
