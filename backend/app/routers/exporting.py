from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from ..core import projects
from ..deps import Con, Root
from ..services import manuscript as ms

router = APIRouter(prefix="/api/projects/{slug}", tags=["引用檢查與匯出"])


class ExportIn(BaseModel):
    format: Literal["docx", "md", "odt", "latex", "html"] = "docx"
    title: str = ""
    university: str = ""
    department: str = ""
    degree: str = ""
    author: str = ""
    advisor: str = ""
    date: str = ""
    allow_issues: bool = False


@router.get("/citations/report")
def report(con: Con) -> dict[str, Any]:
    return ms.citation_report(con)


@router.post("/citations/link-manual")
def link_manual(con: Con) -> dict[str, int]:
    return {"converted": ms.link_manual(con)}


@router.post("/exports")
def export(slug: str, body: ExportIn, con: Con, root: Root) -> dict[str, Any]:
    if not body.allow_issues and not ms.citation_report(con)["ok"]:
        raise HTTPException(409, "還有對不到文獻庫的引用；請先修正，或勾選「仍要匯出」")
    title = body.title.strip() or projects.info(slug)["name"]
    ext = {"latex": "tex"}.get(body.format, body.format)
    name = projects.safe_filename(f"{title[:40]}-{datetime.now():%Y%m%d-%H%M%S}.{ext}")
    out = root / "exports" / name
    if body.format == "docx":
        out.write_bytes(ms.to_docx(con, title, body.model_dump()))
    else:
        md = ms.to_markdown(con, title)
        out.write_text(md, "utf-8") if body.format == "md" else ms.pandoc(md, body.format, out)
    return {"file": name, "size": out.stat().st_size, "path": str(out)}


@router.get("/exports")
def list_exports(root: Root) -> list[dict[str, Any]]:
    fs = sorted((f for f in (root / "exports").iterdir() if f.is_file()), key=lambda f: -f.stat().st_mtime)
    return [{"file": f.name, "size": f.stat().st_size, "modified": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="seconds")} for f in fs]


@router.get("/exports/{name}")
def download(name: str, root: Root) -> FileResponse:
    p = root / "exports" / projects.safe_filename(name)
    if not p.is_file():
        raise HTTPException(404, "找不到檔案")
    return FileResponse(p, filename=p.name)
