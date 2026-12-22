"""模組 6：文獻缺口雷達與論點圖譜。"""
from fastapi import APIRouter

from ..deps import Con
from ..services import gaps as svc

router = APIRouter(prefix="/api/projects/{slug}", tags=["gaps"])


@router.get("/gaps")
def gaps(con: Con):
    return svc.analyse(con)


@router.get("/arguments")
def arguments(con: Con):
    return svc.arguments(con)
