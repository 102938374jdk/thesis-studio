from __future__ import annotations

import importlib
import os
import pkgutil
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import config, routers
from .core.llm import LLMError


def create_app() -> FastAPI:
    app = FastAPI(title="thesis-studio", version="0.1.0")
    # 只接受本機 Host，擋 DNS rebinding；不開 CORS（開發時由 Vite proxy 轉發）。
    # 本系統沒有登入機制：THESIS_ALLOWED_HOSTS 只能填有外層驗證的網址（例如私人的 Codespaces 轉發埠）
    extra = [h.strip() for h in os.environ.get("THESIS_ALLOWED_HOSTS", "").split(",") if h.strip() and "*" not in h]
    hosts = ["localhost", "127.0.0.1", *extra]
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*hosts, "testserver"])

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and request.method not in ("GET", "HEAD", "OPTIONS"):
            host = origin.split("://")[-1].split(":")[0]
            if host not in hosts:
                return JSONResponse({"detail": "拒絕跨來源請求"}, 403)
        return await call_next(request)

    @app.exception_handler(LLMError)
    async def llm_error(_: Request, exc: LLMError):
        return JSONResponse({"detail": str(exc)}, 502)

    for m in pkgutil.iter_modules(routers.__path__):
        mod = importlib.import_module(f"{routers.__name__}.{m.name}")
        for attr in ("global_router", "router"):
            if hasattr(mod, attr):
                app.include_router(getattr(mod, attr))

    dist = config.ROOT / "frontend" / "dist"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "找不到此 API"}, 404)
        f: Path = (dist / path).resolve()
        if path and f.is_file() and f.is_relative_to(dist.resolve()):
            return FileResponse(f)
        if (dist / "index.html").exists():
            return FileResponse(dist / "index.html")
        return JSONResponse({"detail": "前端尚未建置，請在 frontend/ 執行 npm run build"}, 503)

    return app


app = create_app()
