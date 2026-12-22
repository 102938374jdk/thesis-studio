"""防文獻幻覺：任何 AI 產文都要先過這關才會變成可採納的提案。"""
from __future__ import annotations

import re
from typing import Any, Iterable

from . import apa

_PAREN = re.compile(r"[（(]([^（）()]{2,200})[）)]")
_CITE = re.compile(r"^(.{1,80}?)[,，]\s*((?:19|20)\d{2}[a-z]?|n\.d\.)(?:[,，].*)?$")
_NARR = re.compile(r"[（(]((?:19|20)\d{2})[a-z]?(?:[,，][^（）()]*)?[）)]")
_CLAIM = re.compile(r"(研究(指出|顯示|發現|證實|表明|結果)|學者(指出|認為|主張)|文獻(指出|顯示)|過去研究|先前研究|實證)")
_SENT = re.compile(r"[^。！？!?\n]+[。！？!?]?")
_NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?%?")


def _norm(x: str) -> str:
    return re.sub(r"[\s.,，、&與和]|等人|等|et al", "", x).casefold()


def _match(author: str, year: str, sources: Iterable[dict]) -> int | None:
    a = _norm(author)
    for s in sources:
        names = apa.author_names(s)
        if names and (s.get("year") or "")[:4] == year[:4] and _norm(names[0]) in a:
            return s["id"]
    return None


def manual_citations(text: str, sources: list[dict]) -> list[dict[str, Any]]:
    """找出手打（非 token）的引用並對照文獻庫。source_id=None 表示庫中沒有。"""
    clean = apa.TOKEN_RE.sub("", text)
    found: list[dict[str, Any]] = []
    for m in _PAREN.finditer(clean):
        for part in re.split(r"[；;]", m[1]):
            c = _CITE.match(part.strip())
            if c and re.search(r"[A-Za-z\u3400-\u9fff]", c[1]):
                found.append({"text": part.strip(), "source_id": _match(c[1], c[2], sources)})
    for m in _NARR.finditer(clean):
        before = re.split(r"[。；，,;：:！？\n]", clean[max(0, m.start() - 60):m.start()])[-1].strip()
        if not before:
            continue
        sid = _match(before, m[1], sources)
        found.append({"text": (before[-16:] + m[0]), "source_id": sid})
    return found


def check(
    text: str, sources: list[dict], allowed_ids: list[int] | None = None, context: str | None = None
) -> dict[str, Any]:
    """
    blocking：引用不存在的來源、超出本節指定文獻、手打且庫中沒有的引用。
    warnings：疑似需要引用卻沒標、出現在提供資料以外的數字（僅在給 context 時）。
    """
    ids = {s["id"] for s in sources}
    cited = list(dict.fromkeys(apa.cited_ids(text)))
    unknown = [i for i in cited if i not in ids]
    outside = [i for i in cited if i in ids and allowed_ids and i not in allowed_ids]
    manual = manual_citations(text, sources)
    unmatched = [m["text"] for m in manual if m["source_id"] is None]
    uncited = [
        s.strip() for s in _SENT.findall(text)
        if _CLAIM.search(s) and not apa.TOKEN_RE.search(s) and not manual_citations(s, sources)
        and not re.search(r"本研究|研究者", s)
    ]
    numbers: list[str] = []
    if context is not None:
        known = set(_NUM.findall(context))
        plain = apa.TOKEN_RE.sub("", text)
        numbers = [n for n in dict.fromkeys(_NUM.findall(plain)) if n not in known and len(n) > 1]
    return {
        "ok": not (unknown or outside or unmatched),
        "cited_ids": [i for i in cited if i in ids],
        "unknown_ids": unknown, "outside_ids": outside, "unmatched_manual": unmatched,
        "uncited_claims": uncited, "unsupported_numbers": numbers,
    }
