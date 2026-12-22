"""瀏覽器版進入點（Pyodide）。前端 Worker 呼叫 handle()，等同送一個 HTTP 請求給 FastAPI。

瀏覽器裡沒有執行緒，所以把 Starlette/FastAPI 丟到執行緒池的同步函式改成直接執行。
"""
from __future__ import annotations

import anyio.to_thread
import anyio.lowlevel


async def _inline(func, *args, **_kw):
    return func(*args)


anyio.to_thread.run_sync = _inline

_app = None


def _get_app():
    global _app
    if _app is None:
        from .main import create_app

        _app = create_app()
    return _app


async def handle(method: str, path: str, headers: list[tuple[str, str]], body: bytes) -> tuple[int, dict[str, str], bytes]:
    raw, _, query = path.partition("?")
    from urllib.parse import unquote

    scope = {
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": method,
        "scheme": "http", "path": unquote(raw), "raw_path": raw.encode(), "query_string": query.encode(), "root_path": "",
        "headers": [(b"host", b"localhost"), *((k.lower().encode(), v.encode()) for k, v in headers)],
        "client": ("127.0.0.1", 0), "server": ("localhost", 80), "state": {},
    }
    sent = False
    status, out_headers, chunks = 500, {}, []

    async def receive():
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg):
        nonlocal status, out_headers
        if msg["type"] == "http.response.start":
            status = msg["status"]
            out_headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in msg["headers"]}
        elif msg["type"] == "http.response.body":
            chunks.append(bytes(msg.get("body", b"")))

    await _get_app()(scope, receive, send)
    return status, out_headers, b"".join(chunks)


# ---- 瀏覽器版專用：分段載入、切換使用者、雲端同步打包 ----------------------------
def use_home(name: str) -> None:
    """每個帳號一個資料夾；未登入用 guest。"""
    import os
    from pathlib import Path

    if not name.isalnum():
        raise ValueError("home")
    p = Path("/data") / name
    p.mkdir(parents=True, exist_ok=True)
    os.environ["THESIS_STUDIO_HOME"] = str(p)


def load_stats() -> None:
    from .main import include

    include(_get_app(), "quant")


def _sync_files(root) -> list[tuple[str, bytes]]:
    """同步範圍：資料庫、版本紀錄、草稿、資料集。文獻原檔（PDF）與匯出檔太大，不上雲端。"""
    from .core import projects

    tmp = root / ".sync.sqlite"
    try:
        projects._backup_db(root / "project.sqlite", tmp)
        out = [("project.sqlite", tmp.read_bytes())]
    finally:
        tmp.unlink(missing_ok=True)
    for f in [root / "versions.json", *sorted((root / "drafts").glob("*")), *sorted((root / "datasets").glob("*"))]:
        if f.is_file():
            out.append((f.relative_to(root).as_posix(), f.read_bytes()))
    return out


def _digest(root) -> str:
    """看內容而不是檔案位元組：SQLite 每次備份的檔頭都不同。草稿檔是資料庫的副本，不必計入。"""
    import hashlib

    from . import db

    h = hashlib.sha256()
    with db.session(root / "project.sqlite") as con:
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'chunks_fts%' ORDER BY name")]
        for n in names:
            if n in db.ADDED and not con.execute(f'SELECT 1 FROM "{n}" LIMIT 1').fetchone():
                continue
            h.update(f"\0{n}\0".encode())
            for row in con.execute(f'SELECT * FROM "{n}" ORDER BY rowid'):
                h.update(repr(tuple(row)).encode())
    for f in [root / "versions.json", *sorted((root / "datasets").glob("*"))]:
        if f.is_file():
            h.update(f"\0{f.name}\0".encode() + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def _dir(slug: str, archived: bool = False):
    from .core import projects

    return projects._archived_dir(slug) if archived else projects.project_dir(slug)


def sync_list() -> list[dict]:
    """cloud.json 放在專案資料夾內，封存或復原時跟著走：{cid, rev, sha}"""
    import json

    from .core import projects

    out = []
    for archived, items in ((False, [(p["slug"], p["name"]) for p in projects.list_all()]),
                            (True, [(p["id"], p["name"]) for p in projects.list_archived()])):
        for slug, name in items:
            f = _dir(slug, archived) / "cloud.json"
            state = json.loads(f.read_text("utf-8")) if f.exists() else {}
            out.append({"slug": slug, "name": name, "archived": archived, "cid": state.get("cid"), "rev": state.get("rev", 0), "sha": state.get("sha")})
    return out


def sync_mark(slug: str, archived: bool, cid: str | None, rev: int, sha: str | None) -> None:
    import json

    f = _dir(slug, archived) / "cloud.json"
    if cid is None:
        f.unlink(missing_ok=True)
    else:
        f.write_text(json.dumps({"cid": cid, "rev": rev, "sha": sha}), "utf-8")


def sync_export(slug: str, known_sha: str | None) -> tuple[str, bytes | None]:
    """內容和上次同步相同時不打包。"""
    import io
    import zipfile

    root = _dir(slug)
    sha = _digest(root)
    if sha == known_sha:
        return sha, None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in _sync_files(root):
            z.writestr(n, b)
    return sha, buf.getvalue()


def sync_pull(data: bytes, slug: str | None, expect_sha: str | None, name: str, cid: str, rev: int) -> str | None:
    """用雲端內容覆蓋（或新建）專案。本機在這段時間又被改過就回 None，什麼都不動。"""
    import io
    import shutil
    import sqlite3
    import zipfile

    from . import config, db
    from .core import projects

    if slug and _digest(_dir(slug)) != expect_sha:
        return None
    ws = config.workspaces_dir()
    new = ws / ".incoming"
    shutil.rmtree(new, ignore_errors=True)
    for d in projects.SUBDIRS:
        (new / d).mkdir(parents=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for n in z.namelist():
                target = (new / n).resolve()
                if n not in ("project.sqlite", "versions.json") and n.split("/")[0] not in ("drafts", "datasets") or not target.is_relative_to(new):
                    raise ValueError(f"不允許的路徑 {n}")
                target.write_bytes(z.read(n))
        con = sqlite3.connect(new / "project.sqlite")
        try:
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("資料庫損毀")
        finally:
            con.close()
        db.init_db(new / "project.sqlite")
        sha = _digest(new)
        if slug:
            old = _dir(slug)
            for keep in ("sources", "exports"):  # 這台裝置才有的檔案要留著
                shutil.rmtree(new / keep)
                shutil.move(str(old / keep), str(new / keep))
            projects.rmtree(old)
        else:
            slug = projects._free_slug(projects.slugify(name))
        shutil.move(str(new), str(ws / slug))
    finally:
        shutil.rmtree(new, ignore_errors=True)
    sync_mark(slug, False, cid, rev, sha)
    return slug


def sync_fork(slug: str) -> str:
    """兩邊都改過：把本機版本另存成新專案，不丟任何一邊。"""
    from datetime import datetime

    from .core import projects

    name = projects.info(slug)["name"]
    new = projects.duplicate(slug, f"{name}（這台裝置的版本 {datetime.now():%m-%d %H:%M}）"[:200])
    return new


def adopt_guest() -> int:
    """登入後，把未登入時建立的專案搬進帳號。"""
    from . import config

    old = config.home().name
    use_home("guest")
    src = config.workspaces_dir()
    use_home(old)
    return _move_all(src)


def release_to_guest() -> None:
    """刪除帳號後，把這台裝置上的專案留給未登入狀態使用。"""
    from . import config

    src = config.workspaces_dir()
    use_home("guest")
    _move_all(src)


def _move_all(src) -> int:
    """把 src 的專案搬到目前的資料夾"""
    import shutil

    from . import config
    from .core import projects

    n = 0
    if src == config.workspaces_dir():
        return 0
    for p in list(src.iterdir()):
        if projects.SLUG_RE.match(p.name) and (p / "project.sqlite").exists():
            dst = config.workspaces_dir() / projects._free_slug(p.name)
            shutil.move(str(p), str(dst))
            (dst / "cloud.json").unlink(missing_ok=True)
            n += 1
    return n


def wipe_home() -> None:
    import shutil

    from . import config

    shutil.rmtree(config.home())


def sync_archive(slug: str) -> None:
    from .core import projects

    projects.archive(slug)
