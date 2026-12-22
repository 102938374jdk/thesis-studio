"""模組 3（量化）＋模組 8：資料集、轉換與分析。"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .. import db
from ..core import projects
from ..deps import Con, Root
from .. import stats as engine
from ..stats import data, plain

router = APIRouter(prefix="/api/projects/{slug}", tags=["量化分析"])
global_router = APIRouter(prefix="/api", tags=["量化分析"])

MAX_UPLOAD = 30 * 1024 * 1024


class TransformIn(BaseModel):
    type: str
    name: str | None = None
    columns: list[str] | None = None
    column: str | None = None
    minuend: str | None = None
    subtrahend: str | None = None
    min: float | None = None
    max: float | None = None
    min_valid: int | None = None
    rules: str | None = None
    op: str | None = None
    value: str | None = None


class AnalysisIn(BaseModel):
    dataset_id: int | None = None
    kind: str
    title: str = ""
    params: dict = {}


def _bad(e: Exception) -> HTTPException:
    return HTTPException(400, str(e))


def _dataset(con: sqlite3.Connection, dataset_id: int) -> dict:
    row = db.row_to_dict(con.execute("SELECT * FROM datasets WHERE id=?", (dataset_id,)).fetchone())
    if row is None:
        raise HTTPException(404, "找不到資料集")
    return row


def load_frame(root: Path, ds: dict):
    """讀原始檔並重放 transforms，回傳 (DataFrame, 欄位標籤)。"""
    path = root / "datasets" / ds["file_name"]
    if not path.is_file():
        raise HTTPException(404, f"資料檔「{ds['file_name']}」已遺失，請重新上傳。")
    try:
        df, labels = data.load_file(path)
        return data.replay(df, ds["transforms"]), labels
    except engine.AnalysisError as e:
        raise _bad(e) from e


def _save_transforms(con: sqlite3.Connection, root: Path, ds: dict, transforms: list[dict]) -> dict:
    df, labels = load_frame(root, {**ds, "transforms": transforms})
    db.update_row(con, "datasets", ds["id"],
                  {"transforms": transforms, "columns": data.column_info(df, labels), "n_rows": len(df)},
                  {"transforms", "columns", "n_rows"})
    return _dataset(con, ds["id"])


@global_router.get("/analysis-kinds")
def analysis_kinds():
    return [k.meta() for k in engine.REGISTRY.values()]


@router.get("/datasets")
def list_datasets(con: Con):
    return db.all_dicts(con.execute("SELECT * FROM datasets ORDER BY id"))


@router.post("/datasets")
def upload_dataset(con: Con, root: Root, file: UploadFile = File(...), name: str = Form("")):
    filename = file.filename or "data.csv"
    if Path(filename).suffix.lower() not in data.EXTENSIONS:
        raise HTTPException(400, "只支援 csv、xlsx、xls、sav 檔。")
    raw = file.file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(400, "檔案超過 30 MB，請先刪除不需要的欄位或分割檔案。")
    folder = root / "datasets"
    folder.mkdir(exist_ok=True)
    stored = projects.store_file(folder, filename, raw)
    try:
        df, labels = data.load_file(folder / stored)
    except engine.AnalysisError as e:
        (folder / stored).unlink(missing_ok=True)
        raise _bad(e) from e
    new_id = con.execute(
        "INSERT INTO datasets(name,file_name,n_rows,columns_json) VALUES(?,?,?,?)",
        (name.strip() or Path(filename).stem, stored, len(df), db.dumps(data.column_info(df, labels))),
    ).lastrowid
    return _dataset(con, new_id)


@router.get("/datasets/{dataset_id}/preview")
def preview(dataset_id: int, con: Con, root: Root, limit: int = 50):
    df, _ = load_frame(root, _dataset(con, dataset_id))
    return {"columns": list(df.columns), "rows": data.records(df, max(1, min(limit, 1000))), "total": len(df)}


@router.post("/datasets/{dataset_id}/transforms")
def add_transform(dataset_id: int, body: TransformIn, con: Con, root: Root):
    ds = _dataset(con, dataset_id)
    return _save_transforms(con, root, ds, ds["transforms"] + [body.model_dump(exclude_none=True)])


@router.delete("/datasets/{dataset_id}/transforms/{index}")
def delete_transform(dataset_id: int, index: int, con: Con, root: Root):
    ds = _dataset(con, dataset_id)
    if not 0 <= index < len(ds["transforms"]):
        raise HTTPException(404, "找不到這個轉換步驟")
    remaining = ds["transforms"][:index] + ds["transforms"][index + 1:]
    try:
        return _save_transforms(con, root, ds, remaining)
    except HTTPException as e:
        raise HTTPException(400, f"無法刪除：後續步驟依賴它產生的欄位，請先刪除後面的步驟。（{e.detail}）") from e


@router.delete("/datasets/{dataset_id}")
def delete_dataset(dataset_id: int, con: Con, root: Root):
    ds = _dataset(con, dataset_id)
    con.execute("DELETE FROM datasets WHERE id=?", (dataset_id,))
    (root / "datasets" / ds["file_name"]).unlink(missing_ok=True)
    return {"ok": True}


def _explained(row: dict) -> dict:
    return {**row, "plain": plain.explain(row["kind"], row["params"], row["result"])}


def _analysis(con: sqlite3.Connection, analysis_id: int) -> dict:
    row = db.row_to_dict(con.execute("SELECT * FROM analyses WHERE id=?", (analysis_id,)).fetchone())
    if row is None:
        raise HTTPException(404, "找不到分析結果")
    return _explained(row)


@router.get("/analyses")
def list_analyses(con: Con, kind: str | None = None):
    rows = (con.execute("SELECT * FROM analyses WHERE kind=? ORDER BY id DESC", (kind,)) if kind
            else con.execute("SELECT * FROM analyses ORDER BY id DESC"))
    return [_explained(r) for r in db.all_dicts(rows)]


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: int, con: Con):
    return _analysis(con, analysis_id)


@router.delete("/analyses/{analysis_id}")
def delete_analysis(analysis_id: int, con: Con):
    _analysis(con, analysis_id)
    con.execute("DELETE FROM analyses WHERE id=?", (analysis_id,))
    return {"ok": True}


@router.post("/analyses")
def create_analysis(body: AnalysisIn, con: Con, root: Root):
    kind = engine.REGISTRY.get(body.kind)
    if kind is None:
        raise HTTPException(400, f"不支援的分析類型「{body.kind}」。")
    df, dataset_id = None, None
    if kind.needs_dataset:
        if body.dataset_id is None:
            raise HTTPException(400, f"「{kind.label}」需要先選擇資料集。")
        dataset_id = body.dataset_id
        df, _ = load_frame(root, _dataset(con, dataset_id))
    try:
        res = engine.run(df, body.kind, body.params)
    except engine.AnalysisError as e:
        raise _bad(e) from e
    new_id = con.execute(
        "INSERT INTO analyses(dataset_id,kind,title,params_json,result_json) VALUES(?,?,?,?,?)",
        (dataset_id, body.kind, body.title.strip() or kind.label, db.dumps(body.params),
         json.dumps(res, ensure_ascii=False, allow_nan=False)),
    ).lastrowid
    return _analysis(con, new_id)
