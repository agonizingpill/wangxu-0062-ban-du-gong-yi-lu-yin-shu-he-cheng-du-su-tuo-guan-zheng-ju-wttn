"""Require confirmation of the actual preserved recording and byte range evidence."""
from pydantic import BaseModel
from core.errors import DomainError
from domain import edition_catalog as cat,patch_proposal


class RetentionInput(BaseModel):
    vault_slip:cat.Code
    source_ref:cat.Code
    source_sha256:cat.Digest
    from_ms:cat.Milliseconds
    to_ms:cat.Milliseconds


def record(conn,edit,data,actor):
    original=patch_proposal.source(conn,edit["chapter"],edit["seq"])
    if (data.source_ref,data.source_sha256,data.from_ms,data.to_ms)!=tuple(
        original[key] for key in ("source_ref","source_sha256","source_from_ms","source_to_ms")
    ):
        raise DomainError(409,"Vault slip must exactly retain the original master digest and edit span")
    return conn.execute(
        "INSERT INTO original_retention(edit,vault_slip,source_ref,source_sha256,from_ms,to_ms,verified_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (edit["code"],data.vault_slip,data.source_ref,data.source_sha256,data.from_ms,data.to_ms,actor),
    ).fetchone()
