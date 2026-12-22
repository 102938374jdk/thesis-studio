"""模組 3（質性）：第二位編碼者、找文字、研究手札、表格與品質檢查。"""
from __future__ import annotations

from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from .. import db
from ..deps import Con
from ..services import coding, qualwork as svc

router = APIRouter(prefix="/api/projects/{slug}", tags=["qual"])
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MemoKind = Literal["memo", "reflection", "decision", "member_check", "peer"]


class Span(BaseModel):
    transcript_id: int
    start: int
    end: int


class SecondIn(Span):
    code_id: int


class BulkIn(BaseModel):
    code_id: int
    items: list[Span]


class MemoIn(BaseModel):
    kind: MemoKind = "memo"
    date: str = ""
    title: str
    text: str = ""
    transcript_id: int | None = None
    code_id: int | None = None


class TableIn(BaseModel):
    kind: str


def _quote(con, s: Span) -> str:
    row = con.execute("SELECT text FROM transcripts WHERE id=?", (s.transcript_id,)).fetchone()
    if not row:
        raise HTTPException(404, "找不到逐字稿")
    if not 0 <= s.start < s.end <= len(row["text"]) or not row["text"][s.start:s.end].strip():
        raise HTTPException(400, "選取範圍不正確")
    return row["text"][s.start:s.end]


@router.get("/qual/overview")
def overview(con: Con):
    return svc.overview(con)


# 第二位編碼者 ---------------------------------------------------------
@router.get("/transcripts/{tid}/second")
def list_second(tid: int, con: Con):
    return db.all_dicts(con.execute(
        "SELECT g.*,'' AS memo,c.name AS code_name,c.color FROM second_codings g JOIN codes c ON c.id=g.code_id "
        "WHERE g.transcript_id=? ORDER BY g.start,g.id", (tid,)))


@router.post("/second-codings")
def add_second(body: SecondIn, con: Con):
    coding.get_code(con, body.code_id)
    q = _quote(con, body)
    return {"id": con.execute('INSERT INTO second_codings(transcript_id,code_id,start,"end",quote) VALUES(?,?,?,?,?)',
                              (body.transcript_id, body.code_id, body.start, body.end, q)).lastrowid}


@router.delete("/second-codings/{gid}")
def delete_second(gid: int, con: Con):
    if not con.execute("DELETE FROM second_codings WHERE id=?", (gid,)).rowcount:
        raise HTTPException(404, "找不到編碼")
    return {"ok": True}


@router.get("/qual/agreement")
def agreement(con: Con):
    return svc.agreement(con)


# 分析輔助 -------------------------------------------------------------
@router.get("/qual/saturation")
def saturation(con: Con):
    return svc.saturation(con)


@router.get("/qual/cooccurrence")
def cooccurrence(con: Con):
    return svc.cooccurrence(con)


@router.get("/qual/search")
def search(con: Con, q: str = ""):
    return svc.search(con, q)


@router.post("/codings/bulk")
def bulk(body: BulkIn, con: Con):
    coding.get_code(con, body.code_id)
    n = 0
    for s in body.items:
        q = _quote(con, s)
        key = (s.transcript_id, body.code_id, s.start, s.end)
        if not con.execute('SELECT 1 FROM codings WHERE transcript_id=? AND code_id=? AND start=? AND "end"=?', key).fetchone():
            con.execute('INSERT INTO codings(transcript_id,code_id,start,"end",quote) VALUES(?,?,?,?,?)', (*key, q))
            n += 1
    return {"created": n}


# 研究手札 -------------------------------------------------------------
def _memo_ok(body: MemoIn, con) -> tuple:
    if not body.title.strip():
        raise HTTPException(400, "請寫標題")
    if body.code_id is not None:
        coding.get_code(con, body.code_id)
    if body.transcript_id is not None and not con.execute("SELECT 1 FROM transcripts WHERE id=?", (body.transcript_id,)).fetchone():
        raise HTTPException(404, "找不到逐字稿")
    return body.kind, body.date, body.title.strip(), body.text, body.transcript_id, body.code_id


@router.get("/memos")
def list_memos(con: Con):
    return db.all_dicts(con.execute(
        "SELECT m.*,t.title AS transcript_title,c.name AS code_name FROM memos m LEFT JOIN transcripts t ON t.id=m.transcript_id "
        "LEFT JOIN codes c ON c.id=m.code_id ORDER BY m.date DESC,m.id DESC"))


@router.post("/memos")
def create_memo(body: MemoIn, con: Con):
    return {"id": con.execute("INSERT INTO memos(kind,date,title,text,transcript_id,code_id) VALUES(?,?,?,?,?,?)", _memo_ok(body, con)).lastrowid}


@router.put("/memos/{mid}")
def update_memo(mid: int, body: MemoIn, con: Con):
    if not con.execute("UPDATE memos SET kind=?,date=?,title=?,text=?,transcript_id=?,code_id=? WHERE id=?", (*_memo_ok(body, con), mid)).rowcount:
        raise HTTPException(404, "找不到手札")
    return {"id": mid}


@router.delete("/memos/{mid}")
def delete_memo(mid: int, con: Con):
    if not con.execute("DELETE FROM memos WHERE id=?", (mid,)).rowcount:
        raise HTTPException(404, "找不到手札")
    return {"ok": True}


# 表格與匯出 -----------------------------------------------------------
@router.get("/qual/tables/{kind}")
def get_table(kind: str, con: Con):
    return svc.build(con, kind)


@router.post("/qual/tables")
def save_table(body: TableIn, con: Con):
    return {"analysis_id": svc.save_table(con, body.kind)}


@router.get("/qual/export/{kind}")
def export(kind: str, con: Con):
    names = {**svc.TABLES, "transcripts": "逐字稿附錄", "memos": "研究手札", "coded": "全部編碼段落"}
    if kind not in names:
        raise HTTPException(400, "沒有這種匯出")
    data, mime, ext = (svc.coded_csv(con), "text/csv; charset=utf-8", "csv") if kind == "coded" else (svc.export_docx(con, kind), DOCX, "docx")
    return Response(data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(names[kind] + '.' + ext)}"})
