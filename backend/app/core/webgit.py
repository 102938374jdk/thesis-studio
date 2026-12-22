"""瀏覽器版沒有 git 執行檔：用一個 JSON 檔實作 gitsvc 用到的那幾個指令。

versions.json：{"head": 分支, "branches": {名稱: commit}, "commits": {hash: {parent,date,message,files}}, "blobs": {hash: 內容}}
內容以雜湊去重，所以多次快照不會重複存沒改的章節。
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

FILE = "versions.json"


class WebGitError(Exception):
    pass


def _load(root: Path) -> dict[str, Any]:
    return json.loads((root / FILE).read_text("utf-8"))


def _save(root: Path, d: dict[str, Any]) -> None:
    tmp = root / (FILE + ".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False), "utf-8")
    tmp.replace(root / FILE)


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()


def _tree(root: Path) -> dict[str, str]:
    return {f"drafts/{p.name}": p.read_text("utf-8") for p in sorted((root / "drafts").glob("*")) if p.is_file()}


def _resolve(d: dict[str, Any], ref: str) -> str:
    if ref == "HEAD":
        ref = d["branches"].get(d["head"], "")
    hits = [h for h in d["commits"] if ref and h.startswith(ref)]
    if len(hits) != 1:
        raise WebGitError(f"找不到版本 {ref[:12]}")
    return hits[0]


def run(root: Path, args: tuple[str, ...]) -> str:
    cmd, rest = args[0], args[1:]
    if cmd == "init":
        _save(root, {"head": "main", "branches": {}, "commits": {}, "blobs": {}})
        return ""
    if cmd == "add":
        return ""
    d = _load(root)
    head = d["branches"].get(d["head"])
    if cmd == "status":
        now = {n: _sha(t) for n, t in _tree(root).items()}
        return "" if head and d["commits"][head]["files"] == now else "M drafts"
    if cmd == "commit":
        files = {}
        for n, t in _tree(root).items():
            files[n] = _sha(t)
            d["blobs"][files[n]] = t
        c = {"parent": head, "date": datetime.now().astimezone().isoformat(timespec="seconds"),
             "message": rest[rest.index("-m") + 1].splitlines()[0], "files": files}
        h = _sha(json.dumps(c, ensure_ascii=False, sort_keys=True))
        d["commits"][h], d["branches"][d["head"]] = c, h
        _save(root, d)
        return ""
    if cmd == "rev-parse":
        return _resolve(d, rest[-1].removesuffix("^{commit}"))
    if cmd == "symbolic-ref":
        return d["head"]
    if cmd == "log":
        limit, out = int(rest[0][1:]), []
        while head and len(out) < limit:
            c = d["commits"][head]
            out.append("\x1f".join((head, c["date"], c["message"])))
            head = c["parent"]
        return "\n".join(out)
    if cmd == "branch":
        return "\n".join(sorted(d["branches"]))
    if cmd == "ls-tree":
        return "\n".join(d["commits"][_resolve(d, rest[-1])]["files"])
    if cmd == "show":
        ref, name = rest[0].split(":", 1)
        try:
            return d["blobs"][d["commits"][_resolve(d, ref)]["files"][name]]
        except KeyError:
            raise WebGitError(f"此版本沒有 {name}") from None
    if cmd == "switch":
        name = rest[-1]
        if "-c" in rest:
            d["branches"][name] = head
        else:
            files = d["commits"][d["branches"][name]]["files"]
            for p in (root / "drafts").glob("*"):
                p.unlink()
            for n, h in files.items():
                (root / n).write_text(d["blobs"][h], "utf-8")
        d["head"] = name
        _save(root, d)
        return ""
    raise WebGitError(f"未支援的指令 {cmd}")
