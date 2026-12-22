"""APA 7 中英文格式化。輸出輕量標記：**粗體**（中文期刊／書名）、*斜體*（英文）。"""
from __future__ import annotations

import re
import sys
from typing import Any, Iterable

Source = dict[str, Any]
TOKEN_RE = re.compile(r"\[(@S\d+(?::[^;\]|]+)?(?:\s*;\s*@S\d+(?::[^;\]|]+)?)*)(\|n)?\]")
_ONE = re.compile(r"@S(\d+)(?::([^;\]|]+))?")
_CJK = re.compile(r"[\u3400-\u9fff]")


def is_zh(s: Source) -> bool:
    return s.get("lang", "zh") == "zh"


def author_names(s: Source) -> list[str]:
    """內文引用用的名稱：中文全名、英文姓氏。"""
    out = []
    for a in s.get("authors") or []:
        if a.get("literal"):
            out.append(a["literal"])
        elif is_zh(s):
            out.append(f"{a.get('family', '')}{a.get('given', '')}")
        else:
            out.append(a.get("family", ""))
    return [x for x in out if x]


def _year(s: Source, suffix: str = "") -> str:
    return (s.get("year") or ("無日期" if is_zh(s) else "n.d.")) + suffix


def in_text(s: Source, narrative: bool = False, locator: str = "", suffix: str = "") -> str:
    """單筆引用；括號式不含外層括號。"""
    names, zh, year = author_names(s), is_zh(s), _year(s, suffix)
    if not names:
        t = s["title"]
        names = [f"〈{t}〉" if zh else f"“{t}”"]
    if zh:
        who = f"{names[0]}等人" if len(names) > 2 else ("與" if narrative else "、").join(names)
        loc = f"，{_loc_zh(locator)}" if locator else ""
        return f"{who}（{year}{loc}）" if narrative else f"{who}，{year}{loc}"
    if len(names) > 2:
        who = f"{names[0]} et al."
    elif len(names) == 2:
        who = f"{names[0]} {'與' if narrative else '&'} {names[1]}"
    else:
        who = names[0]
    loc = f", {locator}" if locator else ""
    return f"{who}（{year}{loc}）" if narrative else f"{who}, {year}{loc}"


def _loc_zh(loc: str) -> str:
    m = re.fullmatch(r"pp?\.\s*(\S+)", loc.strip())
    return f"頁 {m[1]}" if m else loc.strip()


def _sort_key(s: Source) -> tuple:
    head = (author_names(s) or [s["title"]])[0]
    return (0 if is_zh(s) else 1, collate(head), s.get("year") or "", s["title"])


def collate(text: str) -> bytes:
    """中文依筆畫（Windows zh-TW 排序鍵；其他平台退回 Big5 碼序，Big5 本身依筆畫編碼）。"""
    if sys.platform == "win32" and _CJK.search(text):
        import ctypes

        fn = ctypes.windll.kernel32.LCMapStringEx
        flag = 0x400  # LCMAP_SORTKEY
        n = fn("zh-TW", flag, text, len(text), None, 0, None, None, 0)
        if n:
            buf = ctypes.create_string_buffer(n)
            fn("zh-TW", flag, text, len(text), buf, n, None, None, 0)
            return buf.raw
    return text.casefold().encode("big5", "replace")


def sort_sources(sources: Iterable[Source]) -> list[Source]:
    return sorted(sources, key=_sort_key)


def suffixes(sources: Iterable[Source]) -> dict[int, str]:
    """同作者同年加 a、b、c。"""
    groups: dict[tuple, list[Source]] = {}
    for s in sort_sources(sources):
        names = author_names(s)
        groups.setdefault((tuple(names) or s["title"], s.get("year", "")), []).append(s)
    return {
        s["id"]: chr(97 + i) for g in groups.values() if len(g) > 1 for i, s in enumerate(g[:26])
    }


def _initials(given: str) -> str:
    parts = [p for p in re.split(r"[\s.]+", given) if p]
    return " ".join("-".join(f"{q[0].upper()}." for q in p.split("-") if q) for p in parts)


def _en_authors(authors: list[dict]) -> str:
    fmt = [
        a.get("literal") or ", ".join(x for x in (a.get("family", ""), _initials(a.get("given", ""))) if x)
        for a in authors
    ]
    if len(fmt) > 20:
        return ", ".join(fmt[:19]) + ", . . . " + fmt[-1]
    return fmt[0] if len(fmt) == 1 else ", ".join(fmt[:-1]) + ", & " + fmt[-1] if fmt else ""


def _link(s: Source) -> str:
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", s.get("doi") or "", flags=re.I).strip()
    return f"https://doi.org/{doi}" if doi else (s.get("url") or "")


def reference(s: Source, suffix: str = "") -> str:
    zh, typ, title = is_zh(s), s.get("type", "article"), s["title"].strip().rstrip("。.")
    vol, iss, pages = s.get("volume", ""), s.get("issue", ""), (s.get("pages") or "").replace("--", "–").replace("-", "–")
    cont, pub, link, year = s.get("container", ""), s.get("publisher", ""), _link(s), _year(s, suffix)
    if zh:
        names = author_names(s)
        if len(names) > 20:
            who = "、".join(names[:19]) + "……" + names[-1]
        else:
            who = "、".join(names)
        head = f"{who}（{year}）。" if who else ""
        tail_year = "" if who else f"（{year}）。"
        if typ in ("article",):
            body = f"{title}。{tail_year}**{cont}**" if cont else f"{title}。{tail_year}"
            if vol:
                body += f"，**{vol}**"
            if iss:
                body += f"（{iss}）" if vol else f"，（{iss}）"
            if pages:
                body += f"，{pages}"
            body = body.rstrip("。") + "。"
        elif typ == "thesis":
            body = f"**{title}**（{cont or '未出版之碩士論文'}）。{tail_year}{pub + '。' if pub else ''}"
        elif typ == "chapter":
            body = f"{title}。{tail_year}載於**{cont}**{f'（頁 {pages}）' if pages else ''}。{pub + '。' if pub else ''}"
        elif typ == "web":
            body = f"**{title}**。{tail_year}{cont + '。' if cont else ''}"
        else:
            body = f"**{title}**。{tail_year}{(pub or cont) + '。' if (pub or cont) else ''}"
        return head + body + link
    who = _en_authors(s.get("authors") or [])
    dot = "" if who.endswith(".") else "."
    head = f"{who}{dot} ({year}). " if who else ""
    ty = "" if who else f" ({year})."
    if typ == "article":
        body = f"{title}.{ty}"
        if cont:
            body += f" *{cont}*"
            if vol:
                body += f", *{vol}*"
            if iss:
                body += f"({iss})" if vol else f", ({iss})"
            if pages:
                body += f", {pages}"
            body += "."
    elif typ == "thesis":
        body = f"*{title}* [{cont or 'Unpublished master’s thesis'}].{ty}{f' {pub}.' if pub else ''}"
    elif typ == "chapter":
        body = f"{title}.{ty} In *{cont}*{f' (pp. {pages})' if pages else ''}.{f' {pub}.' if pub else ''}"
    else:
        tail = pub or cont
        body = f"*{title}*.{ty}{f' {tail}.' if tail else ''}"
    return (head + body + (f" {link}" if link else "")).strip()


def cited_ids(text: str) -> list[int]:
    return [int(m[1]) for t in TOKEN_RE.finditer(text) for m in _ONE.finditer(t[1])]


def render(text: str, by_id: dict[int, Source], suf: dict[int, str] | None = None) -> str:
    """把 [@S1;@S2:p.5] 轉為 APA 內文引用。不存在的來源以醒目標記保留，不默默刪掉。"""
    suf = suf or {}

    def rep(m: re.Match) -> str:
        items = [(int(x[1]), (x[2] or "").strip()) for x in _ONE.finditer(m[1])]
        missing = [i for i, _ in items if i not in by_id]
        if missing:
            return "【來源不存在：" + "、".join(f"S{i}" for i in missing) + "】"
        if m[2]:
            return "、".join(in_text(by_id[i], True, loc, suf.get(i, "")) for i, loc in items)
        items.sort(key=lambda x: _sort_key(by_id[x[0]]))
        return "（" + "；".join(in_text(by_id[i], False, loc, suf.get(i, "")) for i, loc in items) + "）"

    return TOKEN_RE.sub(rep, text)


def missing_fields(s: Source) -> list[str]:
    need = {"authors": "作者", "year": "年份"}
    typ = s.get("type")
    if typ == "article":
        need |= {"container": "期刊名", "volume": "卷", "pages": "頁碼"}
    elif typ == "book":
        need |= {"publisher": "出版社"}
    elif typ == "thesis":
        need |= {"publisher": "學校"}
    elif typ == "web":
        need |= {"url": "網址"}
    return [label for k, label in need.items() if not s.get(k)]
