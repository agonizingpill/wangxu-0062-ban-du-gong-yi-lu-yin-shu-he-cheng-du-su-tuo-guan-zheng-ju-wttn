"""Register an edit, retention vault, renewed permission and the publisher handoff."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import edition_catalog as cat,patch_proposal,publisher_ticket,retention_vault,synthetic_license

router=APIRouter(tags=["Synthesis permission and retained original recording"])


@router.post("/chapters/{code}/edits",status_code=201)
def propose(code:cat.Code,data:patch_proposal.EditInput,_user=Depends(allow("operator"))):
    with transaction() as conn:
        return patch_proposal.add(conn,cat.chapter(conn,code,phase="reviewed"),data)


@router.get("/edits/{code}/evidence")
def evidence(code:cat.Code,_user=Depends(allow())):
    with transaction() as conn:
        row=patch_proposal.fetch(conn,code)
        retained=conn.execute("SELECT * FROM original_retention WHERE edit=%s",(code,)).fetchone()
        return {"edit":row,"retained_original":retained}


@router.post("/edits/{code}/retention",status_code=201)
def vault(code:cat.Code,data:retention_vault.RetentionInput,user=Depends(allow("operator"))):
    with transaction() as conn:
        return retention_vault.record(conn,patch_proposal.fetch(conn,code,write=True),data,user["username"])


@router.post("/edits/{code}/grants",status_code=201)
def grant(code:cat.Code,data:synthetic_license.GrantInput,user=Depends(allow("admin"))):
    with transaction() as conn:
        patch_proposal.fetch(conn,code,write=True)
        return synthetic_license.grant(conn,code,data,user["username"])


@router.post("/edits/{code}/grants/{ref}/withdraw")
def withdraw(code:cat.Code,ref:cat.Code,user=Depends(allow("admin"))):
    with transaction() as conn:
        patch_proposal.fetch(conn,code,write=True)
        return synthetic_license.revoke(conn,code,ref,user["username"])


@router.post("/edits/{code}/ticket",status_code=201)
def issue(code:cat.Code,data:publisher_ticket.TicketInput,user=Depends(allow("admin"))):
    with transaction() as conn:
        edit=patch_proposal.fetch(conn,code,write=True)
        cat.chapter(conn,edit["chapter"],lock=True,phase="reviewed")
        return publisher_ticket.issue(conn,edit,data,user["username"])


@router.get("/edits/{code}/ticket")
def ticket(code:cat.Code,_user=Depends(allow())):
    with transaction() as conn:
        patch_proposal.fetch(conn,code)
        return publisher_ticket.read(conn,code)
