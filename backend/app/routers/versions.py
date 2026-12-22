"""模組 11：版本時光機（Git 邏輯在 core/gitsvc）。不用 Con：gitsvc 自行開關資料庫。"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..core import gitsvc
from ..deps import Root

router = APIRouter(prefix="/api/projects/{slug}", tags=["versions"])


class MessageIn(BaseModel):
    message: str = ""


class RefIn(BaseModel):
    ref: str


class NameIn(BaseModel):
    name: str


def _exists(root, ref: str) -> str:
    if not gitsvc.REF_RE.match(ref):
        raise HTTPException(400, "版本代號不正確")
    if not gitsvc.git(root, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}", check=False).strip():
        raise HTTPException(404, "找不到這個版本")
    return ref


@router.get("/versions")
def history(slug: str, root: Root):
    return gitsvc.history(slug)


@router.post("/versions")
def snapshot(slug: str, body: MessageIn, root: Root):
    h = gitsvc.snapshot(slug, body.message)
    return {"hash": h, "changed": h is not None}


@router.get("/versions/diff")
def diff(slug: str, root: Root, a: str, b: str | None = None):
    _exists(root, a)
    if b:
        _exists(root, b)
    return gitsvc.diff(slug, a, b or None)


@router.post("/versions/restore")
def restore(slug: str, body: RefIn, root: Root):
    h = gitsvc.restore(slug, _exists(root, body.ref))
    return {"hash": h, "changed": h is not None}


@router.post("/branches")
def create_branch(slug: str, body: NameIn, root: Root):
    gitsvc.create_branch(slug, body.name.strip())
    return gitsvc.history(slug)


@router.post("/branches/switch")
def switch_branch(slug: str, body: NameIn, root: Root):
    gitsvc.switch_branch(slug, body.name)
    return gitsvc.history(slug)
