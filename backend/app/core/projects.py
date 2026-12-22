"""專案（workspace）生命週期：建立、複製、匯出、匯入、封存。"""
from __future__ import annotations

import io
import os
import re
import secrets
import shutil
import sqlite3
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .. import config, db

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
SUBDIRS = ("sources", "datasets", "drafts", "exports")

SKELETON: list[tuple[str, int, list[str]]] = [
    ("緒論", 6000, ["研究背景與動機", "研究目的", "研究問題與假設", "名詞釋義", "研究範圍與限制"]),
    ("文獻探討", 15000, ["理論基礎", "核心變項之意涵與測量", "變項間關係之相關研究", "研究缺口與概念架構"]),
    ("研究方法", 8000, ["研究設計與架構", "研究對象與抽樣", "研究工具", "資料蒐集程序", "資料分析方法", "研究倫理"]),
    ("研究結果", 12000, ["描述統計與前提假設檢定", "量化分析結果", "質性分析結果", "混合方法統整"]),
    ("討論、結論與建議", 9000, ["綜合討論", "結論", "實務建議", "研究限制與未來研究方向"]),
]

# 其他論文類型的章節安排（依教育類碩博士論文常見寫法）
_INTRO = ("緒論", 6000, ["研究動機與目的", "研究問題", "名詞釋義", "研究範圍與限制"])
_END = ("結論與建議", 6000, ["結論", "建議"])
OUTLINES: dict[str, list[tuple[str, int, list[str]]]] = {
    "mixed": SKELETON,
    "survey": [
        _INTRO,
        ("文獻探討", 15000, ["變項一之意涵與相關理論", "變項二之意涵與相關理論", "變項三之意涵與相關理論", "各變項之相關研究"]),
        ("研究設計與實施", 8000, ["研究架構", "研究對象", "研究方法與工具", "研究流程", "資料處理"]),
        ("研究結果與討論", 14000, ["各變項之現況分析", "不同背景變項之差異分析", "各變項之相關分析", "各變項之預測或結構關係分析", "綜合討論"]),
        _END],
    "experiment": [
        _INTRO,
        ("文獻探討", 15000, ["教學方法之意涵與理論", "學習成效之意涵與理論", "其他變項之意涵與理論", "教學方法與學習成效之相關研究"]),
        ("研究設計與實施", 9000, ["研究設計", "研究對象", "教學設計與流程", "研究工具", "研究流程", "資料分析"]),
        ("研究結果與討論", 12000, ["研究樣本之基本資料分析", "教學對學習成效之影響", "不同背景變項對學習成效之影響", "綜合討論"]),
        _END],
    "qualitative": [
        _INTRO,
        ("文獻探討", 15000, ["核心概念一之意涵與理論", "核心概念二之意涵與理論", "相關研究"]),
        ("研究方法與實施", 9000, ["研究方法", "研究場域與參與者", "研究架構與流程", "資料蒐集與分析", "研究信實度", "研究倫理"]),
        ("研究結果與討論", 15000, ["研究問題一之結果", "研究問題二之結果", "困難與解決策略", "綜合討論"]),
        _END],
}


def project_dir(slug: str) -> Path:
    if not SLUG_RE.match(slug):
        raise HTTPException(400, "專案代號格式不正確")
    p = config.workspaces_dir() / slug
    if not (p / "project.sqlite").exists():
        raise HTTPException(404, f"找不到專案：{slug}")
    return p


def db_path(slug: str) -> Path:
    return project_dir(slug) / "project.sqlite"


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-")
    return s if len(s) >= 3 else f"thesis-{datetime.now():%Y%m%d}-{secrets.token_hex(2)}"


def _free_slug(base: str) -> str:
    slug, i = base, 2
    while (config.workspaces_dir() / slug).exists():
        slug, i = f"{base}-{i}", i + 1
    return slug


def _set_meta(con: sqlite3.Connection, **kv: str) -> None:
    con.executemany("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", list(kv.items()))


def create(name: str, description: str = "", slug: str | None = None, outline: str = "mixed") -> str:
    from . import gitsvc

    if slug and not SLUG_RE.match(slug):
        raise HTTPException(400, "專案代號只能用小寫英數與連字號")
    slug = _free_slug(slug or slugify(name))
    root = config.workspaces_dir() / slug
    for d in SUBDIRS:
        (root / d).mkdir(parents=True)
    db.init_db(root / "project.sqlite")
    with db.session(root / "project.sqlite") as con:
        _set_meta(con, name=name, description=description, created_at=datetime.now().isoformat(timespec="seconds"))
        for n, (title, words, secs) in enumerate(OUTLINES[outline], 1):
            cid = con.execute(
                "INSERT INTO chapters(number,title,target_words) VALUES(?,?,?)", (n, title, words)
            ).lastrowid
            con.executemany(
                "INSERT INTO sections(chapter_id,number,title) VALUES(?,?,?)",
                [(cid, i, t) for i, t in enumerate(secs, 1)],
            )
    gitsvc.init(root)
    gitsvc.snapshot(slug, "建立專案骨架")
    return slug


def info(slug: str) -> dict[str, Any]:
    root = project_dir(slug)
    with db.session(root / "project.sqlite") as con:
        meta = {r["key"]: r["value"] for r in con.execute("SELECT * FROM meta")}

        def n(t: str) -> int:
            return con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]

        counts = {t: n(t) for t in ("sources", "datasets", "transcripts", "analyses")}
        words = con.execute("SELECT COALESCE(SUM(LENGTH(text)),0) FROM blocks").fetchone()[0]
    return {
        "slug": slug, "name": meta.get("name", slug), "description": meta.get("description", ""),
        "created_at": meta.get("created_at", ""), "counts": counts, "characters": words,
        "updated_at": datetime.fromtimestamp((root / "project.sqlite").stat().st_mtime).isoformat(timespec="seconds"),
    }


def list_all() -> list[dict[str, Any]]:
    out = [
        info(p.name) for p in config.workspaces_dir().iterdir()
        if p.is_dir() and SLUG_RE.match(p.name) and (p / "project.sqlite").exists()
    ]
    return sorted(out, key=lambda x: x["updated_at"], reverse=True)


def rename(slug: str, name: str | None, description: str | None) -> None:
    with db.session(db_path(slug)) as con:
        if name:
            _set_meta(con, name=name)
        if description is not None:
            _set_meta(con, description=description)


def _backup_db(src: Path, dst: Path) -> None:
    with closing(sqlite3.connect(src)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b)


def duplicate(slug: str, name: str) -> str:
    from . import gitsvc

    src = project_dir(slug)
    new = _free_slug(slugify(name))
    dst = config.workspaces_dir() / new
    # 不複製 .git：新專案從自己的歷史開始；向量索引可重建
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns(".git", "lancedb", "project.sqlite*", "versions.json", "cloud.json", ".sync*"))
    _backup_db(src / "project.sqlite", dst / "project.sqlite")
    rename(new, name, None)
    gitsvc.init(dst)
    gitsvc.snapshot(new, f"由 {slug} 複製")
    return new


def export_zip(slug: str) -> bytes:
    root = project_dir(slug)
    buf = io.BytesIO()
    tmp = root / f".export-{secrets.token_hex(4)}.sqlite"
    try:
        _backup_db(root / "project.sqlite", tmp)
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(tmp, "project.sqlite")
            for d in SUBDIRS:
                for f in (root / d).rglob("*"):
                    if f.is_file():
                        z.write(f, f.relative_to(root).as_posix())
    finally:
        tmp.unlink(missing_ok=True)
    return buf.getvalue()


def import_zip(data: bytes, name: str | None = None) -> str:
    from . import gitsvc

    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise HTTPException(400, "不是有效的 zip 檔") from e
    names = z.namelist()
    if "project.sqlite" not in names:
        raise HTTPException(400, "壓縮檔內沒有 project.sqlite")
    if sum(i.file_size for i in z.infolist()) > 4 * 1024**3:
        raise HTTPException(400, "解壓後超過 4GB，已拒絕")
    slug = _free_slug(slugify(name or "imported"))
    root = config.workspaces_dir() / slug
    for d in SUBDIRS:
        (root / d).mkdir(parents=True)
    base = root.resolve()
    try:
        for n in names:
            if n.endswith("/"):
                continue
            target = (root / n).resolve()
            ok = n == "project.sqlite" or n.split("/")[0] in SUBDIRS
            if not ok or not target.is_relative_to(base):
                raise HTTPException(400, f"壓縮檔含不允許的路徑：{n}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(n))
        try:
            db.init_db(root / "project.sqlite")
        except sqlite3.DatabaseError as e:
            raise HTTPException(400, "project.sqlite 已損毀或格式不符") from e
        if name:
            rename(slug, name, None)
        gitsvc.init(root)
        gitsvc.snapshot(slug, "由 zip 匯入")
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return slug


def rmtree(p: Path) -> None:
    """Git 物件檔在 Windows 是唯讀，需先解除才刪得掉。"""
    def writable(fn, path, _exc):
        os.chmod(path, 0o700)
        fn(path)

    shutil.rmtree(p, onexc=writable)


def _trash() -> Path:
    p = config.workspaces_dir() / ".trash"
    p.mkdir(exist_ok=True)
    return p


def _archived_dir(name: str) -> Path:
    p = _trash() / name
    if not SLUG_RE.match(name) or not (p / "project.sqlite").exists():
        raise HTTPException(404, "找不到封存的專案")
    return p


def list_archived() -> list[dict[str, Any]]:
    out = []
    for p in _trash().iterdir():
        if SLUG_RE.match(p.name) and (p / "project.sqlite").exists():
            with db.session(p / "project.sqlite") as con:
                row = con.execute("SELECT value FROM meta WHERE key='name'").fetchone()
            out.append({"id": p.name, "name": row[0] if row else p.name})
    return sorted(out, key=lambda x: x["id"])


def restore_archived(name: str) -> str:
    src = _archived_dir(name)
    slug = _free_slug(re.sub(r"-\d{14}$", "", name))
    shutil.move(str(src), str(config.workspaces_dir() / slug))
    return slug


def delete_archived(name: str) -> None:
    """永久刪除；只能刪已封存的專案。"""
    rmtree(_archived_dir(name))


def archive(slug: str) -> str:
    """不永久刪除：移到 workspaces/.trash。"""
    src = project_dir(slug)
    dst = _trash() / f"{slug}-{datetime.now():%Y%m%d%H%M%S}"
    shutil.move(str(src), str(dst))
    return str(dst)


def safe_filename(name: str) -> str:
    name = Path(name.replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(". ") or "file"
    return name[-120:]


def store_file(folder: Path, name: str, data: bytes) -> str:
    name = safe_filename(name)
    p, i = folder / name, 2
    while p.exists():
        p = folder / f"{Path(name).stem}-{i}{Path(name).suffix}"
        i += 1
    p.write_bytes(data)
    return p.name
