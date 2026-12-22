"""知識圖譜：文獻、章節、變項三類節點。"""
from __future__ import annotations

from collections import Counter

from .. import db
from ..core import apa
from . import gaps, health

NO_CITE_OK = ("研究目的", "研究問題")


def build(con) -> dict:
    sources = gaps.load(con)
    blocks = health.load_blocks(con)
    sections = db.all_dicts(con.execute(
        "SELECT s.id,s.title,s.number,c.number AS chapter FROM sections s JOIN chapters c ON c.id=s.chapter_id "
        "ORDER BY c.number,s.number"))
    weights: Counter = Counter()
    has_text: set[int] = set()
    for b in blocks:
        if b["type"] != "analysis" and health.plain(b["text"]):
            if b["type"] != "heading":
                has_text.add(b["section_id"])
            for sid in health.citations(b["text"], sources):
                weights[(b["section_id"], sid)] += 1
    per_source, per_section = Counter(), Counter()
    for (sec, src), w in weights.items():
        per_source[src] += w
        per_section[sec] += w
    total = sum(per_source.values())

    nodes, links, issues = [], [], []
    labels: dict[str, str] = {}
    for s in sources:
        flags = []
        n = per_source[s["id"]]
        if not n:
            flags.append("uncited")
        elif n >= 5 and n / total > 0.25:
            flags.append("overused")
        nid, label = f"s{s['id']}", apa.in_text(s, True)
        labels[nid] = label
        nodes.append({"id": nid, "type": "source", "label": label, "detail": s["title"],
                      "cite_count": n, "flags": flags})
        if "overused" in flags:
            issues.append({"type": "overused", "label": f"{label} 引用過度集中",
                           "detail": f"被引用 {n} 次，占全文引用 {n / total:.0%}。", "node_ids": [nid]})
    for s in sections:
        flags = []
        label = f"{s['chapter']}.{s['number']} {s['title']}"
        nid = f"c{s['id']}"
        if s["id"] not in has_text:
            flags.append("no_text")
        elif not per_section[s["id"]] and s["chapter"] != 4 and not any(k in s["title"] for k in NO_CITE_OK):
            flags.append("orphan")
            issues.append({"type": "orphan", "label": f"{label} 沒有任何引用",
                           "detail": "本節已有內容，但沒有連到任何文獻。", "node_ids": [nid]})
        nodes.append({"id": nid, "type": "section", "label": label, "detail": f"第{s['chapter']}章",
                      "cite_count": per_section[s["id"]], "flags": flags})
    links += [{"source": f"c{sec}", "target": f"s{src}", "type": "cites", "weight": w}
              for (sec, src), w in sorted(weights.items())]

    variables: dict[str, list[int]] = {}
    for s in sources:
        for name in dict.fromkeys(n for n, _ in s["variables"]):
            variables.setdefault(name, []).append(s["id"])
    for name, ids in variables.items():
        nodes.append({"id": f"v{name}", "type": "variable", "label": name, "detail": f"{len(ids)} 篇文獻",
                      "cite_count": sum(per_source[i] for i in ids), "flags": []})
        links += [{"source": f"s{i}", "target": f"v{name}", "type": "studies", "weight": 1} for i in ids]

    uncited = [f"s{s['id']}" for s in sources if not per_source[s["id"]]]
    if uncited:
        issues.append({"type": "uncited", "label": f"{len(uncited)} 筆文獻尚未被引用",
                       "detail": "、".join(labels[i] for i in uncited[:10]), "node_ids": uncited})
    return {"nodes": nodes, "links": links, "issues": issues}
