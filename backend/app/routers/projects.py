from __future__ import annotations

from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from .. import config
from ..core import projects, vectors
from ..core.llm import get_provider

global_router = APIRouter(prefix="/api", tags=["專案與設定"])


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    slug: str | None = None
    outline: Literal[tuple(projects.OUTLINES)] = "mixed"  # type: ignore[valid-type]


class ProjectPatch(BaseModel):
    name: str | None = None
    description: str | None = None


class GuideIn(BaseModel):
    type: Literal[tuple(projects.OUTLINES)]  # type: ignore[valid-type]
    done: list[str] = Field(default=[], max_length=200)


class CopyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


@global_router.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    return projects.list_all()


@global_router.post("/projects")
def create_project(body: ProjectIn) -> dict[str, Any]:
    return projects.info(projects.create(body.name.strip(), body.description, body.slug, body.outline))


@global_router.post("/projects/demo")
def create_demo() -> dict[str, Any]:
    from ..services.demo import build

    return projects.info(build())


@global_router.post("/projects/import")
def import_project(file: UploadFile = File(...), name: str | None = Form(None)) -> dict[str, Any]:
    return projects.info(projects.import_zip(file.file.read(), name))


@global_router.get("/archived")
def archived() -> list[dict[str, Any]]:
    return projects.list_archived()


@global_router.post("/archived/{name}/restore")
def restore_archived(name: str) -> dict[str, Any]:
    return projects.info(projects.restore_archived(name))


@global_router.delete("/archived/{name}")
def delete_archived(name: str) -> dict[str, bool]:
    projects.delete_archived(name)
    return {"ok": True}


@global_router.get("/projects/{slug}/guide")
def get_guide(slug: str) -> dict[str, Any]:
    return projects.guide(slug)


@global_router.put("/projects/{slug}/guide")
def put_guide(slug: str, body: GuideIn) -> dict[str, Any]:
    return projects.guide(slug, body.type, body.done)


@global_router.get("/projects/{slug}")
def get_project(slug: str) -> dict[str, Any]:
    return projects.info(slug)


@global_router.patch("/projects/{slug}")
def patch_project(slug: str, body: ProjectPatch) -> dict[str, Any]:
    projects.rename(slug, body.name, body.description)
    return projects.info(slug)


@global_router.post("/projects/{slug}/copy")
def copy_project(slug: str, body: CopyIn) -> dict[str, Any]:
    return projects.info(projects.duplicate(slug, body.name.strip()))


@global_router.get("/projects/{slug}/archive.zip")
def export_project(slug: str) -> Response:
    return Response(projects.export_zip(slug), media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(slug)}.zip"})


@global_router.delete("/projects/{slug}")
def delete_project(slug: str) -> dict[str, str]:
    return {"moved_to": projects.archive(slug)}


@global_router.get("/settings")
def get_settings() -> dict[str, Any]:
    import shutil

    p = get_provider()
    return {"settings": config.load_settings(), "provider": {"name": p.name, "is_ai": p.is_ai, "is_local": p.is_local, **p.status()},
            "embedding": vectors.backend_name(), "pandoc": shutil.which("pandoc") is not None}


@global_router.put("/settings")
def put_settings(body: dict[str, Any]) -> dict[str, Any]:
    if any("key" in k.lower() for k in body):
        raise HTTPException(400, "API Key 請設成環境變數，不會寫入設定檔")
    if body.get("provider", "offline") not in ("offline", "anthropic", "openai_compatible", "cli"):
        raise HTTPException(400, "不支援的 provider")
    if not 5 <= float(body.get("timeout_seconds", 240)) <= 1800:
        raise HTTPException(400, "逾時秒數需介於 5–1800")
    config.save_settings(body)
    return get_settings()


@global_router.post("/settings/test")
def test_provider() -> dict[str, Any]:
    p = get_provider()
    if not p.is_ai:
        return {"ok": True, "reply": "離線樣板模式，無需連線"}
    return {"ok": True, "reply": p.generate("你是連線測試。", "請只回覆兩個字：正常", 1000)[:200]}
