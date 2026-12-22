"""在 Pyodide 內代替 TestClient，讓同一套測試驗證 app.web 橋接。"""
import httpx
from pyodide.ffi import run_sync

from app import web


class WebClient:
    def __init__(self):
        web._app = None
        web.load_stats()
        self.cookies = httpx.Cookies()

    def request(self, method, url, **kw):
        req = httpx.Client(base_url="http://localhost").build_request(method, url, **kw)
        status, headers, body = run_sync(web.handle(method, req.url.raw_path.decode(), list(req.headers.items()), req.read()))
        return httpx.Response(status, headers=headers, content=body, request=req)

    def __getattr__(self, name):
        if name in ("get", "post", "put", "patch", "delete"):
            return lambda url, **kw: self.request(name.upper(), url, **kw)
        raise AttributeError(name)
