"""模組 9：混合方法三角檢證台。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import db
from ..deps import Con, Root
from ..services import mixed as svc

router = APIRouter(prefix="/api/projects/{slug}", tags=["mixed"])
RELATIONS = ("convergence", "complementarity", "divergence", "silence", "undecided")
STATUSES = ("open", "explained", "revised_theory")


class JointIn(BaseModel):
    theme: str
    analysis_id: int | None = None
    quant_finding: str = ""
    code_id: int | None = None
    qual_finding: str = ""
    relation: str = "undecided"
    meta_inference: str = ""


class JointPatch(BaseModel):
    theme: str | None = None
    analysis_id: int | None = None
    quant_finding: str | None = None
    code_id: int | None = None
    qual_finding: str | None = None
    relation: str | None = None
    meta_inference: str | None = None


class DeviantIn(BaseModel):
    title: str
    joint_row_id: int | None = None
    evidence: str = ""
    explanation: str = ""
    status: str = "open"


class DeviantPatch(BaseModel):
    title: str | None = None
    joint_row_id: int | None = None
    evidence: str | None = None
    explanation: str | None = None
    status: str | None = None


def _one(con, table: str, row_id: int, what: str) -> dict:
    row = db.row_to_dict(con.execute(f"SELECT * FROM {table} WHERE id=?", (row_id,)).fetchone())
    if not row:
        raise HTTPException(404, f"找不到{what}")
    return row


def _patch_data(body: BaseModel, nullable: set[str]) -> dict:
    return {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None or k in nullable}


def _check_joint(con, data: dict) -> None:
    if "theme" in data and not data["theme"].strip():
        raise HTTPException(400, "主題不可空白")
    if "relation" in data and data["relation"] not in RELATIONS:
        raise HTTPException(400, f"關係只能是 {'、'.join(RELATIONS)}")
    if data.get("analysis_id") is not None:
        _one(con, "analyses", data["analysis_id"], "分析結果")
    if data.get("code_id") is not None:
        _one(con, "codes", data["code_id"], "代碼")


def _joint(con, row: dict) -> dict:
    a = con.execute("SELECT title FROM analyses WHERE id=?", (row["analysis_id"],)).fetchone()
    c = con.execute("SELECT name FROM codes WHERE id=?", (row["code_id"],)).fetchone()
    return {**row, "analysis_title": a[0] if a else None, "code_name": c[0] if c else None,
            "quotes": svc.quotes_for(con, row["code_id"]) if c else []}


@router.get("/joint-rows")
def list_joint(con: Con):
    return [_joint(con, r) for r in db.all_dicts(con.execute("SELECT * FROM joint_rows ORDER BY id"))]


@router.post("/joint-rows/auto")
def auto_joint(con: Con):
    res = svc.auto_match(con)
    res["created"] = [_joint(con, _one(con, "joint_rows", i, "列")) for i in res["created"]]
    return res


@router.post("/joint-rows")
def create_joint(body: JointIn, con: Con):
    data = body.model_dump()
    _check_joint(con, data)
    rid = con.execute(f"INSERT INTO joint_rows({','.join(data)}) VALUES({','.join('?' * len(data))})",
                      list(data.values())).lastrowid
    return _joint(con, _one(con, "joint_rows", rid, "列"))


@router.patch("/joint-rows/{rid}")
def patch_joint(rid: int, body: JointPatch, con: Con):
    _one(con, "joint_rows", rid, "聯合展示列")
    data = _patch_data(body, {"analysis_id", "code_id"})
    _check_joint(con, data)
    db.update_row(con, "joint_rows", rid, data, set(JointPatch.model_fields))
    return _joint(con, _one(con, "joint_rows", rid, "聯合展示列"))


@router.delete("/joint-rows/{rid}")
def delete_joint(rid: int, con: Con):
    _one(con, "joint_rows", rid, "聯合展示列")
    con.execute("DELETE FROM joint_rows WHERE id=?", (rid,))
    return {"ok": True}


def _check_deviant(con, data: dict) -> None:
    if "title" in data and not data["title"].strip():
        raise HTTPException(400, "標題不可空白")
    if "status" in data and data["status"] not in STATUSES:
        raise HTTPException(400, f"狀態只能是 {'、'.join(STATUSES)}")
    if data.get("joint_row_id") is not None:
        _one(con, "joint_rows", data["joint_row_id"], "聯合展示列")


@router.get("/deviant-cases/candidates")
def deviant_candidates(con: Con, root: Root):
    return svc.candidates(con, root)


@router.get("/deviant-cases")
def list_deviant(con: Con):
    return db.all_dicts(con.execute("SELECT * FROM deviant_cases ORDER BY id"))


@router.post("/deviant-cases")
def create_deviant(body: DeviantIn, con: Con):
    data = body.model_dump()
    _check_deviant(con, data)
    did = con.execute(f"INSERT INTO deviant_cases({','.join(data)}) VALUES({','.join('?' * len(data))})",
                      list(data.values())).lastrowid
    return _one(con, "deviant_cases", did, "矛盾案例")


@router.patch("/deviant-cases/{did}")
def patch_deviant(did: int, body: DeviantPatch, con: Con):
    _one(con, "deviant_cases", did, "矛盾案例")
    data = _patch_data(body, {"joint_row_id"})
    _check_deviant(con, data)
    db.update_row(con, "deviant_cases", did, data, set(DeviantPatch.model_fields))
    return _one(con, "deviant_cases", did, "矛盾案例")


@router.delete("/deviant-cases/{did}")
def delete_deviant(did: int, con: Con):
    _one(con, "deviant_cases", did, "矛盾案例")
    con.execute("DELETE FROM deviant_cases WHERE id=?", (did,))
    return {"ok": True}
