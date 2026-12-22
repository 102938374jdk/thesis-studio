"""每個專案一個 SQLite。核心 Schema 集中在此。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- 模組 1：文獻庫 -------------------------------------------------------
CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY,
  type TEXT NOT NULL DEFAULT 'article',      -- article|book|chapter|thesis|conference|web|other
  title TEXT NOT NULL,
  authors_json TEXT NOT NULL DEFAULT '[]',   -- [{family,given}] 或 [{literal}]
  year TEXT NOT NULL DEFAULT '',
  container TEXT NOT NULL DEFAULT '',        -- 期刊名／論文集名／網站名
  volume TEXT NOT NULL DEFAULT '', issue TEXT NOT NULL DEFAULT '', pages TEXT NOT NULL DEFAULT '',
  publisher TEXT NOT NULL DEFAULT '', doi TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
  lang TEXT NOT NULL DEFAULT 'zh',           -- zh|en
  abstract TEXT NOT NULL DEFAULT '', keywords_json TEXT NOT NULL DEFAULT '[]',
  file_name TEXT NOT NULL DEFAULT '',        -- sources/ 內檔名
  method TEXT NOT NULL DEFAULT '',           -- quantitative|qualitative|mixed|review|''
  population TEXT NOT NULL DEFAULT '',       -- 研究對象
  sample_size INTEGER,
  findings TEXT NOT NULL DEFAULT '',
  direction TEXT NOT NULL DEFAULT '',        -- positive|negative|null|mixed|''
  notes TEXT NOT NULL DEFAULT '',
  verified INTEGER NOT NULL DEFAULT 0,       -- 書目是否人工核對
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS source_variables (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  role TEXT NOT NULL DEFAULT 'other'         -- iv|dv|mediator|moderator|control|other
);
CREATE TABLE IF NOT EXISTS source_chunks (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  idx INTEGER NOT NULL, page INTEGER, text TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  text, content='source_chunks', content_rowid='id', tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON source_chunks BEGIN
  INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text); END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON source_chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text); END;

-- 模組 2：論文骨架 -----------------------------------------------------
CREATE TABLE IF NOT EXISTS chapters (
  id INTEGER PRIMARY KEY, number INTEGER NOT NULL, title TEXT NOT NULL,
  target_words INTEGER NOT NULL DEFAULT 8000
);
CREATE TABLE IF NOT EXISTS sections (
  id INTEGER PRIMARY KEY,
  chapter_id INTEGER NOT NULL REFERENCES chapters(id) ON DELETE CASCADE,
  number INTEGER NOT NULL, title TEXT NOT NULL,
  settings_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS blocks (
  id INTEGER PRIMARY KEY,
  section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  type TEXT NOT NULL DEFAULT 'paragraph',    -- paragraph|heading|quote|list|analysis
  text TEXT NOT NULL DEFAULT '',             -- 輕量標記：**粗** *斜* [@S12] [@S12:p.5] [@S12|n]
  analysis_id INTEGER,                       -- type=analysis 時指向 analyses.id
  locked INTEGER NOT NULL DEFAULT 0,
  origin TEXT NOT NULL DEFAULT 'human',      -- human|ai|template
  updated_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS revisions (       -- AI／樣板提案；採納前不動正文
  id INTEGER PRIMARY KEY,
  section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  block_id INTEGER,                          -- NULL = 整節新增段落
  instruction TEXT NOT NULL DEFAULT '',
  before_text TEXT NOT NULL DEFAULT '', after_text TEXT NOT NULL DEFAULT '',
  provider TEXT NOT NULL DEFAULT '', report_json TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL DEFAULT 'pending',    -- pending|accepted|rejected
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 模組 3／8：量化 ------------------------------------------------------
CREATE TABLE IF NOT EXISTS datasets (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL,
  file_name TEXT NOT NULL,                   -- datasets/ 內原始檔（永不覆寫）
  transforms_json TEXT NOT NULL DEFAULT '[]',-- 反向計分／量表加總／差異分數，載入時重放
  n_rows INTEGER NOT NULL DEFAULT 0, columns_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS analyses (
  id INTEGER PRIMARY KEY,
  dataset_id INTEGER REFERENCES datasets(id) ON DELETE SET NULL,
  kind TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  params_json TEXT NOT NULL DEFAULT '{}', result_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 模組 3：質性（只保存遮罩後文本） --------------------------------------
CREATE TABLE IF NOT EXISTS transcripts (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, participant TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL, deid_confirmed INTEGER NOT NULL DEFAULT 0,
  attributes_json TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS codes (
  id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES codes(id) ON DELETE SET NULL,
  name TEXT NOT NULL, level TEXT NOT NULL DEFAULT 'open', -- open|axial|selective
  description TEXT NOT NULL DEFAULT '', color TEXT NOT NULL DEFAULT '#0f766e'
);
CREATE TABLE IF NOT EXISTS codings (
  id INTEGER PRIMARY KEY,
  transcript_id INTEGER NOT NULL REFERENCES transcripts(id) ON DELETE CASCADE,
  code_id INTEGER NOT NULL REFERENCES codes(id) ON DELETE CASCADE,
  start INTEGER NOT NULL, "end" INTEGER NOT NULL, quote TEXT NOT NULL,
  memo TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 編碼簿的收錄規則與主軸編碼角色；第二位編碼者；研究手札
CREATE TABLE IF NOT EXISTS code_notes (
  code_id INTEGER PRIMARY KEY REFERENCES codes(id) ON DELETE CASCADE,
  include TEXT NOT NULL DEFAULT '', exclude TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT ''              -- causal|phenomenon|context|intervening|strategy|consequence|''
);
CREATE TABLE IF NOT EXISTS second_codings (  -- 只用來算一致性，不計入主要編碼的統計
  id INTEGER PRIMARY KEY,
  transcript_id INTEGER NOT NULL REFERENCES transcripts(id) ON DELETE CASCADE,
  code_id INTEGER NOT NULL REFERENCES codes(id) ON DELETE CASCADE,
  start INTEGER NOT NULL, "end" INTEGER NOT NULL, quote TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memos (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL DEFAULT 'memo',         -- memo|reflection|decision|member_check|peer
  date TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, text TEXT NOT NULL DEFAULT '',
  transcript_id INTEGER REFERENCES transcripts(id) ON DELETE SET NULL,
  code_id INTEGER REFERENCES codes(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 模組 5：研究工具 -----------------------------------------------------
CREATE TABLE IF NOT EXISTS instruments (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'scale',        -- scale|interview
  spec_json TEXT NOT NULL DEFAULT '{}',      -- scale:{points,labels,dimensions:[{name,definition}]} interview:{topic,population,questions}
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS instrument_items (
  id INTEGER PRIMARY KEY,
  instrument_id INTEGER NOT NULL REFERENCES instruments(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, dimension TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL, reversed INTEGER NOT NULL DEFAULT 0,
  probes_json TEXT NOT NULL DEFAULT '[]'     -- 訪談追問
);
CREATE TABLE IF NOT EXISTS cvi_ratings (
  item_id INTEGER NOT NULL REFERENCES instrument_items(id) ON DELETE CASCADE,
  expert TEXT NOT NULL, score INTEGER NOT NULL CHECK(score BETWEEN 1 AND 4),
  comment TEXT NOT NULL DEFAULT '', PRIMARY KEY (item_id, expert)
);

-- 模組 7：口試模擬 -----------------------------------------------------
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY, persona TEXT NOT NULL, -- methodologist|theorist|practitioner|apa_police
  section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
  block_id INTEGER REFERENCES blocks(id) ON DELETE CASCADE,
  severity TEXT NOT NULL DEFAULT 'minor',    -- major|minor|praise
  comment TEXT NOT NULL, suggestion TEXT NOT NULL DEFAULT '',
  origin TEXT NOT NULL DEFAULT 'rule',       -- rule|ai
  status TEXT NOT NULL DEFAULT 'open',       -- open|resolved|dismissed
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 模組 9：混合方法 -----------------------------------------------------
CREATE TABLE IF NOT EXISTS joint_rows (
  id INTEGER PRIMARY KEY, theme TEXT NOT NULL,
  analysis_id INTEGER REFERENCES analyses(id) ON DELETE SET NULL,
  quant_finding TEXT NOT NULL DEFAULT '',
  code_id INTEGER REFERENCES codes(id) ON DELETE SET NULL,
  qual_finding TEXT NOT NULL DEFAULT '',
  relation TEXT NOT NULL DEFAULT 'undecided',-- convergence|complementarity|divergence|silence|undecided
  meta_inference TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS deviant_cases (
  id INTEGER PRIMARY KEY, joint_row_id INTEGER REFERENCES joint_rows(id) ON DELETE SET NULL,
  title TEXT NOT NULL, evidence TEXT NOT NULL DEFAULT '', explanation TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'open',       -- open|explained|revised_theory
  created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
"""


# 後來才加的表：舊專案開啟時補建。空的時候不計入同步比對，免得只是升級就被當成「改過」
ADDED = ("code_notes", "memos", "second_codings")


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init_db(path: Path) -> None:
    con = connect(path)
    try:
        con.executescript(SCHEMA)
        con.execute(
            "INSERT INTO meta(key,value) VALUES('schema_version',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(SCHEMA_VERSION),)
        )
        con.commit()
    finally:
        con.close()


@contextmanager
def session(path: Path) -> Iterator[sqlite3.Connection]:
    """成功 commit、例外 rollback、必定關閉（Windows 上未關閉會鎖檔）。"""
    con = connect(path)
    try:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "codes" in have and not have.issuperset(ADDED):
            con.executescript(SCHEMA)
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """*_json 欄位自動解碼並去掉字尾。"""
    if row is None:
        return None
    out: dict[str, Any] = {}
    for k in row.keys():
        if k.endswith("_json"):
            out[k[:-5]] = json.loads(row[k])
        else:
            out[k] = row[k]
    return out


def all_dicts(cur: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [row_to_dict(r) for r in cur.fetchall()]  # type: ignore[misc]


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def update_row(con: sqlite3.Connection, table: str, row_id: int, data: dict[str, Any], allowed: set[str]) -> None:
    """只更新 allowed 內的欄位；list/dict 會寫進對應的 *_json 欄。"""
    cols, vals = [], []
    for k, v in data.items():
        if k not in allowed:
            continue
        if isinstance(v, (list, dict)):
            cols.append(f'"{k}_json"=?')
            vals.append(dumps(v))
        else:
            cols.append(f'"{k}"=?')
            vals.append(int(v) if isinstance(v, bool) else v)
    if cols:
        con.execute(f'UPDATE {table} SET {",".join(cols)} WHERE id=?', (*vals, row_id))
