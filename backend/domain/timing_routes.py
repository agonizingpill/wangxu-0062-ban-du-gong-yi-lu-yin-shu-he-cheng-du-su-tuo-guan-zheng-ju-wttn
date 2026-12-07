"""Queue and inspect speed screening of the original chapter."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import chapter_review,edition_catalog as cat

router=APIRouter(prefix="/chapters/{code}/timing",tags=["Robust autoregressive timing"])


@router.post("",status_code=202)
def estimate(code:cat.Code,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return chapter_review.queue(conn,cat.chapter(conn,code,lock=True,phase="draft"))


@router.get("")
def detail(code:cat.Code,_user=Depends(allow())):
    with transaction() as conn:
        cat.chapter(conn,code)
        return chapter_review.evidence(conn,code)
