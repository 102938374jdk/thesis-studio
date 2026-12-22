from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Annotated, Iterator

from fastapi import Depends

from . import db
from .core import projects


def _root(slug: str) -> Path:
    return projects.project_dir(slug)


Root = Annotated[Path, Depends(_root)]


def _con(root: Root) -> Iterator[sqlite3.Connection]:
    with db.session(root / "project.sqlite") as con:
        yield con


# scope="function"：在送出回應前就 commit，前端緊接著重新查詢才不會讀到舊資料
Con = Annotated[sqlite3.Connection, Depends(_con, scope="function")]
