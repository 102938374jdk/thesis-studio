"""模組 11：學術寫作健康度。"""
from fastapi import APIRouter

from ..deps import Con
from ..services import health as svc

router = APIRouter(prefix="/api/projects/{slug}", tags=["health"])


@router.get("/health")
def health(con: Con):
    return svc.report(con)
