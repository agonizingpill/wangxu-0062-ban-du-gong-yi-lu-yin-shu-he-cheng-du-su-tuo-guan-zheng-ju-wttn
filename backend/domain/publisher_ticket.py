"""Emit a fixed correction record without replacing or deleting the original master."""
from hashlib import sha256
import json
from pydantic import BaseModel
from psycopg.types.json import Jsonb
from core.errors import DomainError
from domain import edition_catalog as cat,synthetic_license


class TicketInput(BaseModel):
    ticket_ref:cat.Code
    verified_grant:cat.Code


def issue(conn,edit,data,actor):
    code=edit["code"]
    grant=synthetic_license.exists(conn,code,data.verified_grant)
    if grant is None or grant["revoked_by"] is not None:
        raise DomainError(409,"A live replacement authorization must be bound to this edit")
    retained=conn.execute("SELECT * FROM original_retention WHERE edit=%s",(code,)).fetchone()
    if retained is None:
        raise DomainError(409,"Retain the original master and exact span before issuing the correction")
    previous=conn.execute(
        "SELECT 1 FROM correction_tickets t JOIN synthetic_edits e ON t.edit=e.code WHERE e.chapter=%s AND e.seq=%s",
        (edit["chapter"],edit["seq"]),
    ).fetchone()
    if previous:
        raise DomainError(409,"That original time span already has a publisher correction ticket")
    body={"original":retained,"replacement":edit}
    digest=sha256(json.dumps(body,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    return conn.execute(
        "INSERT INTO correction_tickets(edit,ticket_ref,verified_grant,source_vault,manifest_sha256,details,approved_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (code,data.ticket_ref,data.verified_grant,retained["vault_slip"],digest,Jsonb(body),actor),
    ).fetchone()


def read(conn,edit):
    row=conn.execute("SELECT * FROM correction_tickets WHERE edit=%s",(edit,)).fetchone()
    if row is None:
        raise DomainError(404,"Correction ticket not signed")
    return {"ticket":row,"shipping_allowed":synthetic_license.exists(conn,edit,row["verified_grant"])["revoked_by"] is None}
