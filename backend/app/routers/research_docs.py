"""研究文件範本：同意書、邀請函、紀錄表。"""
from __future__ import annotations

import json
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Response

from .. import db
from ..deps import Con
from ..services import research_docs as svc

router = APIRouter(prefix="/api/projects/{slug}/research-docs", tags=["研究文件"])


def _info(con) -> dict[str, str]:
    row = con.execute("SELECT value FROM meta WHERE key='research_info'").fetchone()
    return json.loads(row["value"]) if row else {}


@router.get("")
def list_docs(con: Con):
    info = _info(con)
    return {"fields": [{"key": k, "label": l, "value": info.get(k, "")} for k, l in svc.FIELDS],
            "docs": [{"kind": k, "title": t, "use": u} for k, (t, u) in svc.DOCS.items()]}


@router.put("/info")
def save_info(body: dict[str, str], con: Con):
    known = {k for k, _ in svc.FIELDS}
    con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('research_info',?)", (db.dumps({k: v.strip()[:500] for k, v in body.items() if k in known}),))
    return {"ok": True}


@router.get("/{kind}")
def download(kind: str, con: Con):
    if kind not in svc.DOCS:
        raise HTTPException(404, "沒有這種文件")
    return Response(svc.build(kind, _info(con)), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(svc.DOCS[kind][0] + '.docx')}"})
