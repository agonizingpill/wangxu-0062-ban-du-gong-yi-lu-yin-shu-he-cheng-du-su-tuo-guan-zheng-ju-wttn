"""Keep exact source recording digests and contiguous editing window boundaries."""
from pydantic import BaseModel,Field
from core.errors import DomainError
from domain import edition_catalog as cat


class WindowInput(BaseModel):
    source_ref:cat.Code
    source_sha256:cat.Digest
    source_from_ms:cat.Milliseconds
    source_to_ms:cat.Milliseconds
    word_count:int=Field(ge=1,le=250,strict=True)


def records(conn,chapter):
    return conn.execute("SELECT * FROM reading_windows WHERE chapter=%s ORDER BY seq",(chapter,)).fetchall()


def add(conn,chapter,data):
    copies=records(conn,chapter["code"])
    length=data.source_to_ms-data.source_from_ms
    last=copies[-1] if copies else None
    if not 1500<=length<=30_000:
        raise DomainError(422,"Audited reading windows must be 1.5 to 30 seconds")
    if last:
        if (last["source_ref"],last["source_sha256"])!=(data.source_ref,data.source_sha256):
            raise DomainError(409,"A chapter timing audit uses one immutable master")
        if data.source_from_ms!=last["source_to_ms"]:
            raise DomainError(409,"Reading windows must meet exactly in master time order")
    if len(copies)>=240:
        raise DomainError(409,"Use smaller chapters with at most 240 audited windows")
    return conn.execute(
        "INSERT INTO reading_windows(chapter,seq,source_ref,source_sha256,source_from_ms,source_to_ms,word_count) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *",(chapter["code"],len(copies)+1,data.source_ref,data.source_sha256,
                                                   data.source_from_ms,data.source_to_ms,data.word_count),
    ).fetchone()
