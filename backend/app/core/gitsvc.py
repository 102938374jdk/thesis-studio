"""版本時光機。只追蹤 drafts/；原始 PDF、資料集、逐字稿與 SQLite 不進歷史（個資刪了就要真的消失）。"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from .. import config, db
from . import webgit

GITIGNORE = "*\n!.gitignore\n!drafts/\n!drafts/**\n"
REF_RE = re.compile(r"^[0-9a-f]{7,40}$")
BRANCH_RE = re.compile(r"^(?![-/.])(?!.*(\.\.|//|@\{|\.lock$|/$|\.$))[\w\u3400-\u9fff./-]{1,60}$")


def git(root: Path, *args: str, check: bool = True) -> str:
    if config.WEB:
        try:
            return webgit.run(root, args)
        except webgit.WebGitError as e:
            if check:
                raise HTTPException(500, f"版本紀錄失敗：{e}") from e
            return ""
    r = subprocess.run(
        ["git", "-c", "user.name=Thesis Studio", "-c", "user.email=thesis-studio@localhost",
         "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.quotepath=false", *args],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if check and r.returncode != 0:
        raise HTTPException(500, f"Git 失敗：{(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def init(root: Path) -> None:
    if not (root / (webgit.FILE if config.WEB else ".git")).exists():
        git(root, "init", "-b", "main")
    (root / ".gitignore").write_text(GITIGNORE, "utf-8")


def dump_drafts(slug: str) -> None:
    from . import projects

    root = projects.project_dir(slug)
    with db.session(root / "project.sqlite") as con:
        chapters = db.all_dicts(con.execute("SELECT * FROM chapters ORDER BY number"))
        for c in chapters:
            c["sections"] = db.all_dicts(
                con.execute("SELECT * FROM sections WHERE chapter_id=? ORDER BY number", (c["id"],)))
            for s in c["sections"]:
                s["blocks"] = db.all_dicts(con.execute(
                    "SELECT id,position,type,text,analysis_id,locked,origin FROM blocks WHERE section_id=? ORDER BY position",
                    (s["id"],)))
        refs = db.all_dicts(con.execute(
            "SELECT id,type,title,authors_json,year,container,volume,issue,pages,publisher,doi,url,lang FROM sources ORDER BY id"))
    d = root / "drafts"
    (d / "thesis.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=1), "utf-8")
    (d / "references.json").write_text(json.dumps(refs, ensure_ascii=False, indent=1), "utf-8")
    for old in d.glob("ch*.md"):  # 章被刪除時不留殘檔
        old.unlink()
    for c in chapters:
        lines = [f"# 第{c['number']}章 {c['title']}", ""]
        for s in c["sections"]:
            lines += [f"## {c['number']}.{s['number']} {s['title']}", ""]
            for b in s["blocks"]:
                lines += [f"[分析表 {b['analysis_id']}]" if b["type"] == "analysis" else b["text"], ""]
        (d / f"ch{c['number']:02d}.md").write_text("\n".join(lines), "utf-8")


def load_drafts(slug: str, data: list[dict[str, Any]]) -> None:
    """以快照覆寫正文。保留既有 id，讓批註與提案仍對得上。"""
    from . import projects

    with db.session(projects.db_path(slug)) as con:
        for c in data:
            con.execute(
                "INSERT INTO chapters(id,number,title,target_words) VALUES(?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET number=excluded.number,title=excluded.title,target_words=excluded.target_words",
                (c["id"], c["number"], c["title"], c["target_words"]))
            for s in c["sections"]:
                con.execute(
                    "INSERT INTO sections(id,chapter_id,number,title,settings_json) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(id) DO UPDATE SET chapter_id=excluded.chapter_id,number=excluded.number,"
                    "title=excluded.title,settings_json=excluded.settings_json",
                    (s["id"], c["id"], s["number"], s["title"], db.dumps(s.get("settings", {}))))
        keep_b = {b["id"] for c in data for s in c["sections"] for b in s["blocks"]}
        for (bid,) in con.execute("SELECT id FROM blocks").fetchall():
            if bid not in keep_b:
                con.execute("DELETE FROM blocks WHERE id=?", (bid,))
        for c in data:
            for s in c["sections"]:
                for b in s["blocks"]:
                    con.execute(
                        "INSERT INTO blocks(id,section_id,position,type,text,analysis_id,locked,origin) VALUES(?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(id) DO UPDATE SET section_id=excluded.section_id,position=excluded.position,type=excluded.type,"
                        "text=excluded.text,analysis_id=excluded.analysis_id,locked=excluded.locked,origin=excluded.origin",
                        (b["id"], s["id"], b["position"], b["type"], b["text"], b["analysis_id"], b["locked"], b["origin"]))
        keep_s = {s["id"] for c in data for s in c["sections"]}
        for (sid,) in con.execute("SELECT id FROM sections").fetchall():
            if sid not in keep_s:
                con.execute("DELETE FROM sections WHERE id=?", (sid,))
        keep_c = {c["id"] for c in data}
        for (cid,) in con.execute("SELECT id FROM chapters").fetchall():
            if cid not in keep_c:
                con.execute("DELETE FROM chapters WHERE id=?", (cid,))


def _root(slug: str) -> Path:
    from . import projects

    return projects.project_dir(slug)


def snapshot(slug: str, message: str) -> str | None:
    """回傳 commit hash；內容沒變則回 None。"""
    root = _root(slug)
    dump_drafts(slug)
    git(root, "add", "-A")
    if not git(root, "status", "--porcelain").strip():
        return None
    git(root, "commit", "-q", "-m", message.strip() or "快照")
    return git(root, "rev-parse", "HEAD").strip()


def current_branch(root: Path) -> str:
    return git(root, "symbolic-ref", "--short", "HEAD").strip()


def history(slug: str, limit: int = 100) -> dict[str, Any]:
    root = _root(slug)
    raw = git(root, "log", f"-{limit}", "--date=iso-strict", "--pretty=format:%H%x1f%ad%x1f%s", check=False)
    commits = [dict(zip(("hash", "date", "message"), ln.split("\x1f"))) for ln in raw.splitlines() if ln]
    branches = git(root, "branch", "--format=%(refname:short)").split("\n")
    return {"current": current_branch(root), "branches": [b for b in branches if b], "commits": commits}


def _commit(ref: str) -> str:
    if not REF_RE.match(ref):
        raise HTTPException(400, "版本代號不正確")
    return ref


def _files_at(root: Path, ref: str | None) -> dict[str, str]:
    names = [f"drafts/ch{n:02d}.md" for n in range(1, 30)]
    if ref is None:
        return {n: (root / n).read_text("utf-8") for n in names if (root / n).exists()}
    have = set(git(root, "ls-tree", "-r", "--name-only", ref).splitlines())
    return {n: git(root, "show", f"{ref}:{n}") for n in names if n in have}


def diff(slug: str, a: str, b: str | None) -> list[dict[str, str]]:
    """b=None 代表目前工作稿。"""
    root = _root(slug)
    if b is None:
        dump_drafts(slug)
    fa, fb = _files_at(root, _commit(a)), _files_at(root, _commit(b) if b else None)
    return [
        {"file": n.split("/")[-1], "before": fa.get(n, ""), "after": fb.get(n, "")}
        for n in sorted(fa.keys() | fb.keys()) if fa.get(n) != fb.get(n)
    ]


def restore(slug: str, ref: str) -> str | None:
    """還原前先自動快照，所以永遠可以再回來。"""
    root = _root(slug)
    _commit(ref)
    snapshot(slug, "還原前自動快照")
    data = json.loads(git(root, "show", f"{ref}:drafts/thesis.json"))
    load_drafts(slug, data)
    return snapshot(slug, f"還原至 {ref[:7]}")


def create_branch(slug: str, name: str) -> None:
    if not BRANCH_RE.match(name):
        raise HTTPException(400, "分支名稱不正確")
    root = _root(slug)
    snapshot(slug, "開分支前自動快照")
    if name in history(slug)["branches"]:
        raise HTTPException(409, "分支已存在")
    git(root, "switch", "-q", "-c", name)


def switch_branch(slug: str, name: str) -> None:
    root = _root(slug)
    if name not in history(slug)["branches"]:
        raise HTTPException(404, "找不到分支")
    snapshot(slug, "切換分支前自動快照")
    git(root, "switch", "-q", name)
    load_drafts(slug, json.loads((root / "drafts" / "thesis.json").read_text("utf-8")))
