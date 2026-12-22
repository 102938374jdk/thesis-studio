from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import config, db
from ..core import apa, projects
from ..deps import Con, Root
from ..services import library as lib

router = APIRouter(prefix="/api/projects/{slug}", tags=["文獻庫"])


class Author(BaseModel):
    family: str = ""
    given: str = ""
    literal: str = ""


class Variable(BaseModel):
    name: str
    role: Literal["iv", "dv", "mediator", "moderator", "control", "other"] = "other"


class SourcePatch(BaseModel):
    type: Literal["article", "book", "chapter", "thesis", "conference", "web", "other"] | None = None
    title: str | None = Field(None, min_length=1)
    authors: list[Author] | None = None
    year: str | None = None
    container: str | None = None
    volume: str | None = None
    issue: str | None = None
    pages: str | None = None
    publisher: str | None = None
    doi: str | None = None
    url: str | None = None
    lang: Literal["zh", "en"] | None = None
    abstract: str | None = None
    keywords: list[str] | None = None
    method: Literal["quantitative", "qualitative", "mixed", "review", ""] | None = None
    population: str | None = None
    sample_size: int | None = None
    findings: str | None = None
    direction: Literal["positive", "negative", "null", "mixed", ""] | None = None
    notes: str | None = None
    verified: bool | None = None
    variables: list[Variable] | None = None


class SourceIn(SourcePatch):
    title: str = Field(min_length=1)


def _dump(body: SourcePatch) -> dict[str, Any]:
    d = body.model_dump(exclude_unset=True)
    for k in ("authors",):
        if d.get(k) is not None:
            d[k] = [{x: y for x, y in a.items() if y} for a in d[k]]
    return d


def _decorate(s: dict[str, Any], suf: dict[int, str]) -> dict[str, Any]:
    x = suf.get(s["id"], "")
    return {**s, "reference": apa.reference(s, x), "in_text": "（" + apa.in_text(s, suffix=x) + "）",
            "missing_fields": apa.missing_fields(s)}


@router.get("/sources")
def list_sources(con: Con) -> list[dict[str, Any]]:
    rows = lib.all_sources(con)
    suf = apa.suffixes(rows)
    return [_decorate(s, suf) for s in rows]


@router.get("/sources/{sid}")
def get_source(sid: int, con: Con) -> dict[str, Any]:
    s = _decorate(lib.get(con, sid), apa.suffixes(lib.all_sources(con)))
    s["chunks"] = db.all_dicts(con.execute("SELECT id,idx,page,text FROM source_chunks WHERE source_id=? AND idx>0 ORDER BY idx", (sid,)))
    return s


@router.post("/sources")
def add_source(body: SourceIn, con: Con, root: Root) -> dict[str, Any]:
    d = _dump(body)
    if dup := lib.find_duplicate(con, d):
        raise HTTPException(409, f"文獻庫已有相同文獻（S{dup}）")
    return get_source(lib.insert(con, root, d), con)


@router.patch("/sources/{sid}")
def patch_source(sid: int, body: SourcePatch, con: Con, root: Root) -> dict[str, Any]:
    lib.get(con, sid)
    d = _dump(body)
    if (v := d.pop("variables", None)) is not None:
        lib.set_variables(con, sid, v)
    # 明確送 null 只對 sample_size 有意義（清空）
    db.update_row(con, "sources", sid, {k: x for k, x in d.items() if x is not None or k == "sample_size"}, lib.FIELDS)
    if d.keys() & {"title", "abstract", "keywords", "findings"}:
        lib.index(con, root, sid)
    return get_source(sid, con)


@router.delete("/sources/{sid}")
def delete_source(sid: int, con: Con, root: Root) -> dict[str, Any]:
    s = lib.get(con, sid)
    used = [r["id"] for r in con.execute("SELECT id,text FROM blocks") if sid in apa.cited_ids(r["text"])]
    if used:
        raise HTTPException(409, f"此文獻仍被 {len(used)} 個段落引用，請先移除內文引用")
    from ..core import vectors

    con.execute("DELETE FROM sources WHERE id=?", (sid,))
    vectors.remove_source(root, sid)
    if s["file_name"]:
        (root / "sources" / s["file_name"]).unlink(missing_ok=True)
    return {"ok": True}


@router.post("/sources/upload")
def upload(con: Con, root: Root, files: list[UploadFile] = File(...)) -> dict[str, Any]:
    added, skipped, errors = [], [], []
    for f in files:
        name, data = projects.safe_filename(f.filename or "file"), f.file.read()
        ext = Path(name).suffix.lower()
        try:
            pages: list[tuple[int | None, str]] | None = None
            if ext in (".bib", ".bibtex"):
                items = lib.parse_bibtex(lib.decode(data))
            elif ext == ".ris":
                items = lib.parse_ris(lib.decode(data))
            elif ext == ".pdf":
                pages = list(lib.pdf_pages(data))
                items = [lib.guess_biblio(pages, name)]
            elif ext in (".txt", ".md"):
                pages = [(None, lib.decode(data))]
                items = [{**lib.guess_biblio(pages, name), "type": "other"}]
            else:
                raise HTTPException(400, "只支援 PDF、TXT、BibTeX、RIS")
            if not items:
                raise HTTPException(400, "檔案內沒有可辨識的書目")
        except HTTPException as e:
            errors.append({"file": name, "detail": e.detail})
            continue
        except Exception as e:  # 單檔壞掉不應讓整批失敗
            errors.append({"file": name, "detail": f"解析失敗：{type(e).__name__}"})
            continue
        for it in items:
            if dup := lib.find_duplicate(con, it):
                skipped.append({"file": name, "title": it["title"], "duplicate_of": dup})
                continue
            if pages is not None:
                it["file_name"] = projects.store_file(root / "sources", name, data)
            sid = lib.insert(con, root, it, pages)
            note = "掃描檔，抽不到文字；請先 OCR 後重傳" if pages and not any(t.strip() for _, t in pages) else ""
            added.append({"id": sid, "title": it["title"], "note": note})
    return {"added": added, "skipped": skipped, "errors": errors}


@router.get("/sources/{sid}/file")
def source_file(sid: int, con: Con, root: Root) -> FileResponse:
    s = lib.get(con, sid)
    p = root / "sources" / s["file_name"]
    if not s["file_name"] or not p.exists():
        raise HTTPException(404, "原始檔只存在當初上傳的那台裝置；文字內容已同步，可照常搜尋與引用" if config.WEB and s["file_name"] else "此文獻沒有附檔")
    return FileResponse(p, filename=s["file_name"], content_disposition_type="inline")


@router.get("/search")
def search(con: Con, root: Root, q: str, mode: Literal["fulltext", "vector", "hybrid"] = "hybrid") -> list[dict[str, Any]]:
    return lib.search(con, root, q, mode)


@router.post("/search/reindex")
def reindex(con: Con, root: Root) -> dict[str, int]:
    from ..core import vectors

    rows = [{"chunk_id": r["id"], "source_id": r["source_id"], "text": r["text"]} for r in con.execute("SELECT id,source_id,text FROM source_chunks")]
    vectors.rebuild(root, rows)
    return {"chunks": len(rows)}
