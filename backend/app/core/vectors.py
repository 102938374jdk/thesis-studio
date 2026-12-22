"""
本地向量檢索（LanceDB）。預設向量＝字元 n-gram 雜湊：零下載、完全離線，
但屬於「字面相似」而非深層語意；設定 THESIS_EMBED_MODEL 後改用 Ollama 的嵌入模型。
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import numpy as np

from .. import config, db

DIM = 1024


@lru_cache(maxsize=1)
def _hasher():
    from sklearn.feature_extraction.text import HashingVectorizer

    return HashingVectorizer(analyzer="char_wb", ngram_range=(2, 3), n_features=DIM, alternate_sign=True, norm="l2")


def backend_name() -> str:
    m = os.environ.get("THESIS_EMBED_MODEL")
    return f"ollama-{m}" if m else "hash"


def embed(texts: list[str]) -> np.ndarray:
    if model := os.environ.get("THESIS_EMBED_MODEL"):
        import httpx

        r = httpx.post("http://localhost:11434/api/embed", json={"model": model, "input": texts}, timeout=120)
        r.raise_for_status()
        return np.asarray(r.json()["embeddings"], dtype="float32")
    return _hasher().transform(texts).toarray().astype("float32")


def _table_name() -> str:
    return "chunks_" + "".join(c if c.isalnum() else "_" for c in backend_name())


def _open(root: Path):
    import lancedb

    con = lancedb.connect(str(root / "lancedb"))
    try:
        return con, con.open_table(_table_name())
    except Exception:  # 尚未建立；不同版本拋出的例外型別不一
        return con, None


def add(root: Path, rows: list[dict]) -> None:
    """rows: [{chunk_id, source_id, text}]"""
    if not rows or config.WEB:
        return
    vecs = embed([r["text"] for r in rows])
    data = [{**r, "vector": v.tolist()} for r, v in zip(rows, vecs)]
    con, t = _open(root)
    if t is None:
        con.create_table(_table_name(), data=data)
    else:
        t.add(data)


def remove_source(root: Path, source_id: int) -> None:
    if config.WEB:
        return
    _, t = _open(root)
    if t is not None:
        t.delete(f"source_id = {int(source_id)}")


def rebuild(root: Path, rows: list[dict]) -> None:
    if config.WEB:
        return
    con, t = _open(root)
    if t is not None:
        con.drop_table(_table_name())
    add(root, rows)


_cache: dict[str, tuple[tuple, np.ndarray]] = {}


def _search_direct(root: Path, query: str, k: int, source_ids: list[int] | None) -> list[dict]:
    """瀏覽器版：直接從 SQLite 的片段算雜湊向量，記憶體快取，不另存索引。"""
    with db.session(root / "project.sqlite") as con:
        rows = con.execute("SELECT id, source_id, text FROM source_chunks ORDER BY id").fetchall()
    if not rows:
        return []
    key = tuple((r["id"], hash(r["text"])) for r in rows)
    if str(root) not in _cache or _cache[str(root)][0] != key:
        _cache.clear()
        _cache[str(root)] = (key, embed([r["text"] for r in rows]))
    score = _cache[str(root)][1] @ embed([query])[0]
    want = set(source_ids or [])
    order = [i for i in np.argsort(-score) if not want or rows[i]["source_id"] in want]
    return [{"chunk_id": rows[i]["id"], "source_id": rows[i]["source_id"], "text": rows[i]["text"], "score": round(float(score[i]), 4)}
            for i in order[:k]]


def search(root: Path, query: str, k: int = 8, source_ids: list[int] | None = None) -> list[dict]:
    if config.WEB:
        return _search_direct(root, query, k, source_ids) if query.strip() else []
    _, t = _open(root)
    if t is None or not query.strip():
        return []
    q = t.search(embed([query])[0].tolist()).metric("cosine")
    if source_ids:
        q = q.where(f"source_id IN ({','.join(str(int(i)) for i in source_ids)})", prefilter=True)
    return [
        {"chunk_id": r["chunk_id"], "source_id": r["source_id"], "text": r["text"], "score": round(1 - r["_distance"], 4)}
        for r in q.limit(k).to_list()
    ]
