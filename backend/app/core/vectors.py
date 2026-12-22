"""
本地向量檢索（LanceDB）。預設向量＝字元 n-gram 雜湊：零下載、完全離線，
但屬於「字面相似」而非深層語意；設定 THESIS_EMBED_MODEL 後改用 Ollama 的嵌入模型。
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import httpx
import numpy as np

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
    if not rows:
        return
    vecs = embed([r["text"] for r in rows])
    data = [{**r, "vector": v.tolist()} for r, v in zip(rows, vecs)]
    con, t = _open(root)
    if t is None:
        con.create_table(_table_name(), data=data)
    else:
        t.add(data)


def remove_source(root: Path, source_id: int) -> None:
    _, t = _open(root)
    if t is not None:
        t.delete(f"source_id = {int(source_id)}")


def rebuild(root: Path, rows: list[dict]) -> None:
    con, t = _open(root)
    if t is not None:
        con.drop_table(_table_name())
    add(root, rows)


def search(root: Path, query: str, k: int = 8, source_ids: list[int] | None = None) -> list[dict]:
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
