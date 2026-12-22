"""專案（workspace）生命週期：建立、複製、匯出、匯入、封存。"""
from __future__ import annotations

import io
import json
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
    "lab": [
        _INTRO,
        ("文獻探討", 15000, ["理論與原理", "材料或技術之發展", "影響因素之相關研究"]),
        ("實驗方法", 9000, ["實驗設計與變因", "材料與設備", "實驗步驟", "量測與校正方法", "資料處理與誤差分析"]),
        ("結果與討論", 12000, ["量測結果", "各因素之影響", "模型或曲線擬合結果", "誤差來源與綜合討論"]),
        _END],
    "clinical": [
        _INTRO,
        ("文獻探討", 15000, ["疾病或健康議題概述", "介入或評估方法之理論", "相關研究之實證結果"]),
        ("研究方法", 9000, ["研究設計", "研究對象與收案條件", "介入或追蹤流程", "測量工具與結果指標", "統計分析", "研究倫理"]),
        ("研究結果與討論", 12000, ["收案流程與基本資料", "主要結果", "次要結果", "綜合討論"]),
        _END],
    "single_case": [
        _INTRO,
        ("文獻探討", 15000, ["目標行為之意涵與理論", "介入策略之意涵與理論", "相關研究"]),
        ("研究方法", 9000, ["實驗設計", "研究對象與情境", "介入方案", "測量工具與觀察者一致性", "實施程序", "資料分析"]),
        ("研究結果與討論", 12000, ["各階段之表現與變化", "維持與類化效果", "社會效度", "綜合討論"]),
        _END],
    "system": [
        _INTRO,
        ("文獻探討", 15000, ["理論基礎", "相關系統或教材之比較", "評估方法"]),
        ("設計與開發", 9000, ["需求分析", "設計理念與架構", "開發流程與工具", "評估對象與方法", "資料分析"]),
        ("成果與評估", 12000, ["成果展示", "專家評估結果", "使用者評估結果", "修正歷程與綜合討論"]),
        _END],
    "action": [
        _INTRO,
        ("文獻探討", 15000, ["核心理念之意涵與理論", "教學或實務策略", "相關行動研究"]),
        ("研究設計與實施", 9000, ["研究情境與問題", "參與者與研究者角色", "行動方案", "研究流程", "資料蒐集與分析", "研究信實度與倫理"]),
        ("行動歷程與結果", 15000, ["第一循環之歷程與省思", "第二循環之歷程與省思", "行動方案之成效", "困難與解決策略", "綜合討論"]),
        _END],
    "secondary": [
        _INTRO,
        ("文獻探討", 15000, ["理論基礎", "制度或現象之發展背景", "影響因素之相關研究"]),
        ("研究方法", 9000, ["研究架構與假設", "資料來源與樣本", "變項定義與處理", "分析模型"]),
        ("研究結果與討論", 12000, ["描述統計", "主要模型結果", "穩健性檢查", "綜合討論"]),
        _END],
    "text": [
        _INTRO,
        ("文獻探討", 15000, ["理論觀點", "文本或時代背景", "相關研究"]),
        ("研究方法", 9000, ["研究取徑", "文本範圍與選取原則", "分析架構與類目", "分析步驟", "研究信實度"]),
        ("分析與討論", 16000, ["文本概況", "主題一之分析", "主題二之分析", "綜合討論"]),
        _END],
    "review": [
        _INTRO,
        ("文獻探討", 15000, ["核心概念界定", "理論觀點", "既有回顧之不足"]),
        ("研究方法", 9000, ["文獻搜尋策略", "納入與排除標準", "篩選流程", "品質評估", "資料摘錄與統整方法"]),
        ("研究結果與討論", 12000, ["文獻篩選結果", "納入研究之特徵", "品質評估結果", "整合結果", "異質性與發表偏差"]),
        _END],
    "expert": [
        _INTRO,
        ("文獻探討", 15000, ["核心概念之意涵", "相關理論", "評估指標之相關研究"]),
        ("研究方法", 9000, ["研究架構與流程", "指標初稿之形成", "專家遴選", "問卷設計與實施", "資料分析與共識標準"]),
        ("研究結果與討論", 12000, ["各輪意見與修正", "共識結果", "指標權重與排序", "綜合討論"]),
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
        _set_meta(con, name=name, description=description, research_type=outline, created_at=datetime.now().isoformat(timespec="seconds"))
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


def guide(slug: str, kind: str | None = None, done: list[str] | None = None) -> dict[str, Any]:
    """研究步驟頁：研究類型與已勾選的步驟。舊專案沒有記類型時當作「還不確定」。"""
    with db.session(db_path(slug)) as con:
        if kind:
            _set_meta(con, research_type=kind, guide_done=json.dumps([d[:100] for d in done or []], ensure_ascii=False))
        meta = {r["key"]: r["value"] for r in con.execute("SELECT key,value FROM meta WHERE key IN ('research_type','guide_done')")}
    return {"type": meta.get("research_type", "mixed"), "done": json.loads(meta.get("guide_done", "[]"))}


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
