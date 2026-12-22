"""模組 10：知識圖譜。"""
from fastapi import APIRouter

from ..deps import Con
from ..services import graph as svc

router = APIRouter(prefix="/api/projects/{slug}", tags=["graph"])


@router.get("/graph")
def graph(con: Con):
    return svc.build(con)
