"""Propose a separate timing artifact only for a detected anomalous window."""
from pydantic import BaseModel,Field
from core.errors import DomainError
from domain import edition_catalog as cat


class EditInput(BaseModel):
    code:cat.Code
    seq:int=Field(ge=1,le=240,strict=True)
    proposed_clip:cat.Code
    proposed_sha256:cat.Digest
    rendered_ms:int=Field(ge=1500,le=30_000,strict=True)


def source(conn,chapter,seq):
    row=conn.execute("SELECT * FROM reading_windows WHERE chapter=%s AND seq=%s",(chapter,seq)).fetchone()
    if row is None:
        raise DomainError(404,"Original source range not catalogued")
    return row


def add(conn,chapter,data):
    code=chapter["code"]
    finding=conn.execute(
        "SELECT f.*,r.threshold FROM timing_findings f JOIN chapter_rate_reviews r ON f.chapter=r.chapter "
        "WHERE f.chapter=%s AND f.seq=%s",(code,data.seq),
    ).fetchone()
    if finding is None or not finding["anomaly"]:
        raise DomainError(409,"Synthetic timing edits are restricted to measured anomalous windows")
    master=source(conn,code,data.seq)
    if data.proposed_sha256==master["source_sha256"] or data.proposed_clip==master["source_ref"]:
        raise DomainError(409,"Replacement media must be a separate artifact from the original master")
    proposed=master["word_count"]*1000/data.rendered_ms
    if abs(proposed-finding["expected_wps"])>finding["threshold"]:
        raise DomainError(409,"Proposed duration does not return the window within the calibrated rate band")
    return conn.execute(
        "INSERT INTO synthetic_edits(code,chapter,seq,proposed_clip,proposed_sha256,rendered_ms) "
        "VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.code,code,data.seq,data.proposed_clip,data.proposed_sha256,data.rendered_ms),
    ).fetchone()


def fetch(conn,code,*,write=False):
    row=conn.execute("SELECT * FROM synthetic_edits WHERE code=%s"+(" FOR UPDATE" if write else " FOR SHARE"),
                     (code,)).fetchone()
    if row is None:
        raise DomainError(404,"Synthetic timing edit not registered")
    return row
