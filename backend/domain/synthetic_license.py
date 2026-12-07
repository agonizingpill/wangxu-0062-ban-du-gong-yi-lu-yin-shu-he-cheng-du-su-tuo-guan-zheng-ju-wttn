"""Capture an edit-scoped authorization, including later revocation."""
from pydantic import BaseModel
from core.errors import DomainError
from domain.edition_catalog import Code


class GrantInput(BaseModel):
    ref:Code
    rights_receipt:Code
    allows_synthetic_timing:bool


def grant(conn,edit,data,actor):
    if not data.allows_synthetic_timing:
        raise DomainError(409,"General playback permission does not authorize synthetic timing edits")
    return conn.execute(
        "INSERT INTO synthetic_grants(ref,edit,rights_receipt,granted_by) VALUES (%s,%s,%s,%s) RETURNING *",
        (data.ref,edit,data.rights_receipt,actor),
    ).fetchone()


def revoke(conn,edit,ref,actor):
    row=conn.execute("UPDATE synthetic_grants SET revoked_by=COALESCE(revoked_by,%s) "
                     "WHERE edit=%s AND ref=%s RETURNING *",(actor,edit,ref)).fetchone()
    if row is None:
        raise DomainError(404,"Authorization is not assigned to this edit")
    return row


def exists(conn,edit,ref):
    return conn.execute("SELECT * FROM synthetic_grants WHERE edit=%s AND ref=%s FOR SHARE",(edit,ref)).fetchone()
