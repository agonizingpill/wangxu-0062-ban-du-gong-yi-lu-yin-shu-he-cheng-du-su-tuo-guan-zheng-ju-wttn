"""Open audiobook chapters and record immutable master time positions."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import edition_catalog as cat,original_windows,reference_takes

router=APIRouter(tags=["Audiobook versions and master windows"])


@router.post("/editions",status_code=201)
def edition(data:cat.EditionInput,_user=Depends(allow("admin"))):
    with transaction() as conn:
        return cat.add(conn,data)


@router.post("/chapters",status_code=201)
def chapter(data:cat.ChapterInput,_user=Depends(allow("admin"))):
    with transaction() as conn:
        return cat.new_chapter(conn,data)


@router.post("/references",status_code=201)
def reference(data:reference_takes.ReferenceInput,_user=Depends(allow("admin"))):
    with transaction() as conn:
        return reference_takes.add(conn,data)


@router.post("/chapters/{code}/windows",status_code=201)
def windows(code:cat.Code,data:original_windows.WindowInput,_user=Depends(allow("operator"))):
    with transaction() as conn:
        return original_windows.add(conn,cat.chapter(conn,code,lock=True,phase="draft"),data)


@router.get("/chapters/{code}/windows")
def look(code:cat.Code,_user=Depends(allow())):
    with transaction() as conn:
        return {"chapter":cat.chapter(conn,code),"windows":original_windows.records(conn,code)}
