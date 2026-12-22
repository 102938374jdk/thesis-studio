"""模組 5：研究設計與問卷生成、專家效度。"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from .. import db
from ..core.llm import get_provider
from ..deps import Con
from ..services import instruments as svc

router = APIRouter(prefix="/api/projects/{slug}", tags=["instruments"])


class ItemIn(BaseModel):
    dimension: str = ""
    text: str
    reversed: bool = False
    probes: list[str] = []


class ItemPatch(BaseModel):
    dimension: str | None = None
    text: str | None = None
    reversed: bool | None = None
    probes: list[str] | None = None


class InstrumentIn(BaseModel):
    name: str
    kind: str = "scale"
    spec: dict[str, Any] = {}
    items: list[ItemIn] = []


class InstrumentPatch(BaseModel):
    name: str | None = None
    spec: dict[str, Any] | None = None


class ReorderIn(BaseModel):
    ids: list[int]


class GenerateIn(BaseModel):
    per_dimension: int = 5
    reversed_per_dimension: int = 1


class Rating(BaseModel):
    item_id: int
    score: int
    comment: str = ""


class RatingsIn(BaseModel):
    expert: str
    ratings: list[Rating]


def _inst(con, iid: int) -> dict:
    row = db.row_to_dict(con.execute("SELECT * FROM instruments WHERE id=?", (iid,)).fetchone())
    if not row:
        raise HTTPException(404, "找不到研究工具")
    return row


def _items(con, iid: int) -> list[dict]:
    rows = db.all_dicts(con.execute(
        "SELECT * FROM instrument_items WHERE instrument_id=? ORDER BY position,id", (iid,)))
    for r in rows:
        r["reversed"] = bool(r["reversed"])
    return rows


def _item(con, item_id: int) -> dict:
    row = db.row_to_dict(con.execute("SELECT * FROM instrument_items WHERE id=?", (item_id,)).fetchone())
    if not row:
        raise HTTPException(404, "找不到題項")
    row["reversed"] = bool(row["reversed"])
    return row


def _add(con, iid: int, it: ItemIn) -> int:
    if not it.text.strip():
        raise HTTPException(400, "題項文字不可空白")
    pos = con.execute("SELECT COALESCE(MAX(position),0)+1 FROM instrument_items WHERE instrument_id=?",
                      (iid,)).fetchone()[0]
    return con.execute(
        "INSERT INTO instrument_items(instrument_id,position,dimension,text,reversed,probes_json) VALUES(?,?,?,?,?,?)",
        (iid, pos, it.dimension, it.text.strip(), int(it.reversed), db.dumps(it.probes))).lastrowid


@router.get("/instruments")
def list_instruments(con: Con):
    rows = db.all_dicts(con.execute("SELECT * FROM instruments ORDER BY id"))
    return [{**r, "items": _items(con, r["id"])} for r in rows]


@router.post("/instruments")
def create_instrument(body: InstrumentIn, con: Con):
    if body.kind not in ("scale", "interview"):
        raise HTTPException(400, "研究工具類型只能是 scale 或 interview")
    if not body.name.strip():
        raise HTTPException(400, "名稱不可空白")
    iid = con.execute("INSERT INTO instruments(name,kind,spec_json) VALUES(?,?,?)",
                      (body.name.strip(), body.kind, db.dumps(body.spec))).lastrowid
    for it in body.items:
        _add(con, iid, it)
    return get_instrument(iid, con)


@router.get("/instruments/{iid}")
def get_instrument(iid: int, con: Con):
    return {**_inst(con, iid), "items": _items(con, iid)}


@router.patch("/instruments/{iid}")
def patch_instrument(iid: int, body: InstrumentPatch, con: Con):
    _inst(con, iid)
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    db.update_row(con, "instruments", iid, data, {"name", "spec"})
    return get_instrument(iid, con)


@router.delete("/instruments/{iid}")
def delete_instrument(iid: int, con: Con):
    _inst(con, iid)
    con.execute("DELETE FROM instruments WHERE id=?", (iid,))
    return {"ok": True}


@router.post("/instruments/{iid}/items")
def add_item(iid: int, body: ItemIn, con: Con):
    _inst(con, iid)
    return _item(con, _add(con, iid, body))


@router.patch("/instrument-items/{item_id}")
def patch_item(item_id: int, body: ItemPatch, con: Con):
    _item(con, item_id)
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "text" in data and not data["text"].strip():
        raise HTTPException(400, "題項文字不可空白")
    db.update_row(con, "instrument_items", item_id, data, {"dimension", "text", "reversed", "probes"})
    return _item(con, item_id)


@router.delete("/instrument-items/{item_id}")
def delete_item(item_id: int, con: Con):
    _item(con, item_id)
    con.execute("DELETE FROM instrument_items WHERE id=?", (item_id,))
    return {"ok": True}


@router.post("/instruments/{iid}/reorder")
def reorder(iid: int, body: ReorderIn, con: Con):
    _inst(con, iid)
    if sorted(body.ids) != sorted(i["id"] for i in _items(con, iid)):
        raise HTTPException(400, "排序清單必須剛好包含本工具的所有題項")
    con.executemany("UPDATE instrument_items SET position=? WHERE id=?",
                    [(n, i) for n, i in enumerate(body.ids, 1)])
    return get_instrument(iid, con)


@router.post("/instruments/{iid}/generate")
def generate(iid: int, body: GenerateIn, con: Con):
    inst = _inst(con, iid)
    per, rev = body.per_dimension, body.reversed_per_dimension
    if not (1 <= per <= 20 and 0 <= rev <= per):
        raise HTTPException(400, "每構面題數須為 1 至 20，反向題數不可超過每構面題數")
    spec, kind = inst["spec"], inst["kind"]
    dims = [d for d in spec.get("dimensions") or [] if isinstance(d, dict) and str(d.get("name") or "").strip()]
    if kind == "scale" and not dims:
        raise HTTPException(400, "請先在量表設定中填寫構面名稱與操作型定義")
    provider = get_provider()
    if provider.is_ai:
        items = svc.ai_generate(provider, kind, spec, per, rev)
    elif kind == "scale":
        items = svc.offline_scale(dims, per, rev, {i["text"] for i in _items(con, iid)})
    else:
        items = svc.offline_interview(spec)
    return {"provider": provider.name, "items": items}


@router.post("/instruments/{iid}/cvi/ratings")
def rate(iid: int, body: RatingsIn, con: Con):
    _inst(con, iid)
    expert = body.expert.strip()
    if not expert:
        raise HTTPException(400, "請填寫專家代號")
    ids = {i["id"] for i in _items(con, iid)}
    for r in body.ratings:
        if r.item_id not in ids:
            raise HTTPException(400, f"題項 {r.item_id} 不屬於本工具")
        if not 1 <= r.score <= 4:
            raise HTTPException(400, "評分只能是 1 至 4")
        con.execute("INSERT OR REPLACE INTO cvi_ratings(item_id,expert,score,comment) VALUES(?,?,?,?)",
                    (r.item_id, expert, r.score, r.comment))
    return get_cvi(iid, con)


@router.delete("/instruments/{iid}/cvi/experts/{expert}")
def delete_expert(iid: int, expert: str, con: Con):
    _inst(con, iid)
    cur = con.execute("DELETE FROM cvi_ratings WHERE expert=? AND item_id IN "
                      "(SELECT id FROM instrument_items WHERE instrument_id=?)", (expert, iid))
    if not cur.rowcount:
        raise HTTPException(404, "找不到這位專家的評分")
    return {"ok": True}


@router.get("/instruments/{iid}/cvi")
def get_cvi(iid: int, con: Con):
    _inst(con, iid)
    ratings = db.all_dicts(con.execute(
        "SELECT r.* FROM cvi_ratings r JOIN instrument_items i ON i.id=r.item_id WHERE i.instrument_id=?", (iid,)))
    return svc.cvi(_items(con, iid), ratings)


@router.get("/instruments/{iid}/export")
def export(iid: int, con: Con, kind: str = "survey"):
    inst = _inst(con, iid)
    label = {"survey": "問卷", "cvi_form": "專家效度審查表", "interview": "訪談大綱"}.get(kind)
    if not label:
        raise HTTPException(400, "匯出類型只能是 survey、cvi_form 或 interview")
    items = _items(con, iid)
    if not items:
        raise HTTPException(400, "尚無題項，請先新增題項再匯出")
    return Response(
        svc.export_docx(inst, items, kind),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(inst['name'] + '_' + label + '.docx')}"})
