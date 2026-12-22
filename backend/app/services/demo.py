"""範例專案：用 samples/ 走過完整流程。直接呼叫各路由函式，等於順便驗證串接。"""
from __future__ import annotations

import io
import re
import shutil
from typing import Any

from starlette.datastructures import Headers, UploadFile

from .. import config, db
from ..core import gitsvc, projects
from ..routers import instruments, mixed, qual, quant
from . import library as lib
from . import writing as w


def _find(rows: list[dict[str, Any]], key: str) -> int:
    return next(r["id"] for r in rows if key in r["title"])


def build() -> str:
    slug = projects.create("範例：國中教師自我效能與職業倦怠", "模擬資料與虛構中文文獻，僅供熟悉操作", "demo-teacher-burnout")
    root = projects.project_dir(slug)
    try:
        with db.session(root / "project.sqlite") as con:
            _fill(con, root)
        gitsvc.snapshot(slug, "載入範例內容")
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        raise
    return slug


def _body(fn, data: dict[str, Any]):
    """依路由函式的 body 型別註記建立 Pydantic 物件。"""
    import typing

    from pydantic import BaseModel

    for name, tp in typing.get_type_hints(fn).items():
        if isinstance(tp, type) and issubclass(tp, BaseModel):
            return {name: tp(**data)}
    raise TypeError(f"{fn.__name__} 沒有 body 模型")


def _fill(con, root) -> None:
    S = config.samples_dir()
    for item in lib.parse_bibtex((S / "references_en.bib").read_text("utf-8")):
        lib.insert(con, root, {**item, "verified": True, "notes": "書目已於 2026-12-22 經 DOI 核對；研究方法等欄位請自行閱讀原文後填寫"})
    for item in lib.parse_ris((S / "references_zh_fictional.ris").read_text("utf-8")):
        lib.insert(con, root, {**item, "notes": "虛構示範文獻，請勿用於真正的論文"})
    src = lib.all_sources(con)
    a, b, c = (_find(src, k) for k in ("國中教師自我效能", "偏鄉國小", "社會支持經驗"))
    burn, eff = _find(src, "measurement of experienced burnout"), _find(src, "elusive construct")

    # 量化
    up = UploadFile(io.BytesIO((S / "survey.csv").read_bytes()), filename="survey.csv", headers=Headers())
    ds = quant.upload_dataset(con=con, root=root, file=up, name="教師問卷（模擬）")
    did = ds["id"]

    def tf(**kw):
        quant.add_transform(did, con=con, root=root, **_body(quant.add_transform, kw))

    tf(type="reverse", columns=["se4", "st5"], min=1, max=5)
    scales = {"自我效能": ["se1", "se2", "se3", "se4_r", "se5"], "工作壓力": ["st1", "st2", "st3", "st4", "st5_r"],
              "職業倦怠": ["bo1", "bo2", "bo3", "bo4", "bo5"], "社會支持": ["ss1", "ss2", "ss3", "ss4"]}
    for name, cols in scales.items():
        tf(type="mean", name=name, columns=cols, min_valid=len(cols) - 1)

    def run(kind: str, title: str, params: dict) -> dict:
        return quant.create_analysis(con=con, root=root, **_body(quant.create_analysis, {"dataset_id": did, "kind": kind, "title": title, "params": params}))

    desc = run("descriptives", "各量表描述統計", {"columns": list(scales)})
    run("reliability", "自我效能量表信度", {"columns": scales["自我效能"]})
    corr = run("correlation", "自我效能、工作壓力、社會支持與職業倦怠之相關", {"columns": list(scales)})
    med = run("mediation", "自我效能在社會支持與職業倦怠間的中介效果", {"x": "社會支持", "m": "自我效能", "y": "職業倦怠"})

    # 質性
    text = (S / "interview.txt").read_text("utf-8")
    tid = qual.create_transcript(con=con, **_body(qual.create_transcript, {
        "title": "T01 訪談", "participant": "T01", "text": text, "attributes": {}, "deid_confirmed": True}))["id"]
    code = lambda **kw: qual.create_code(con=con, **_body(qual.create_code, kw))["id"]  # noqa: E731
    axial = code(name="支持系統", level="axial", description="行政與同儕支持")
    for name, parent, keys in (("行政支持", axial, ("主任", "行政")), ("同儕支持", axial, ("同事", "同儕")),
                               ("工作壓力來源", None, ("壓力", "家長")), ("自我效能", None, ("有把握", "做得到", "信心"))):
        cid = code(name=name, parent_id=parent)
        pos = next((p for k in keys for ln in re.finditer(r"^T01：.*$", text, re.M) if (p := text.find(k, ln.start() + 4, ln.end())) >= 0), -1)
        if pos >= 0:
            start = max(text.rfind(x, 0, pos) for x in "。\n：？") + 1
            ends = [e for x in "。\n？" if (e := text.find(x, pos)) >= 0]
            qual.create_coding(con=con, **_body(qual.create_coding, {
                "transcript_id": tid, "code_id": cid, "start": start, "end": min(ends, default=len(text) - 1) + 1, "memo": ""}))
    mixed.auto_joint(con=con)

    # 研究工具
    instruments.create_instrument(con=con, **_body(instruments.create_instrument, {
        "name": "教師自我效能量表（草稿）", "kind": "scale",
        "spec": {"points": 5, "labels": ["非常不同意", "不同意", "普通", "同意", "非常同意"],
                 "dimensions": [{"name": "教學效能", "definition": "教師相信自己能調整教學方法、讓不同程度的學生理解課程內容"}]},
        "items": [{"dimension": "教學效能", "text": "我能依學生的程度調整教學方法。", "reversed": False},
                  {"dimension": "教學效能", "text": "學生聽不懂時，我常不知道該怎麼辦。", "reversed": True}]}))

    # 正文
    secs = {(r["c"], r["n"]): r["id"] for r in con.execute(
        "SELECT s.id,s.number n,c.number c FROM sections s JOIN chapters c ON c.id=s.chapter_id")}

    def write(key: tuple[int, int], *blocks: str | int) -> None:
        w.save_blocks(con, secs[key], [
            {"type": "analysis", "text": "", "analysis_id": x} if isinstance(x, int) else {"type": "paragraph", "text": x} for x in blocks])

    con.execute("UPDATE sections SET settings_json=? WHERE id=?", (db.dumps({
        **w.DEFAULT_SETTINGS, "research_questions": "國中教師自我效能與職業倦怠的關係為何？",
        "operational_definitions": "自我效能：受試者在教師自我效能量表的平均得分，分數愈高代表效能感愈高",
        "source_ids": [a, b, burn, eff]}), secs[(2, 3)]))
    write((1, 1), "近年國中教師的工作負荷受到關注。範例研究指出自我效能與職業倦怠呈負相關[@S%d]，但偏鄉國小教師樣本中兩者關聯未達顯著[@S%d]。" % (a, b),
          "本研究關心的是：當教師獲得較多社會支持時，是否較有把握處理教學現場的問題，並因此較不容易感到倦怠。")
    write((2, 2), f"職業倦怠的測量常以 Maslach 與 Jackson 發展的量表為起點[@S{burn}]；教師效能感的測量則可參考[@S{eff}|n]。")
    write((4, 1), desc["result"]["text"], desc["id"], corr["result"]["text"], corr["id"])
    write((4, 2), med["result"]["text"], med["id"])
    write((4, 3), f"受訪教師多次提到行政與同儕支持，與先前訪談研究的方向相近[@S{c}]。")
