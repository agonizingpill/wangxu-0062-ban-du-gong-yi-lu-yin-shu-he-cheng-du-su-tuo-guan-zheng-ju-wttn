"""Registrar for recording edition and chapter boundaries."""
from typing import Annotated
from pydantic import BaseModel,Field,StringConstraints
from core.errors import DomainError

Code=Annotated[str,StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{2,35}$")]
Title=Annotated[str,StringConstraints(strip_whitespace=True,min_length=3,max_length=120)]
Digest=Annotated[str,StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Milliseconds=Annotated[int,Field(ge=0,le=43_200_000,strict=True)]


class EditionInput(BaseModel):
    code:Code
    title:Title
    voice_style:Title


class ChapterInput(BaseModel):
    code:Code
    edition:Code
    chapter_no:int=Field(ge=1,le=500,strict=True)


def add(conn,data):
    return conn.execute("INSERT INTO reading_editions(code,title,voice_style) VALUES (%s,%s,%s) RETURNING *",
                        (data.code,data.title,data.voice_style)).fetchone()


def new_chapter(conn,data):
    return conn.execute("INSERT INTO source_chapters(code,edition,chapter_no) VALUES (%s,%s,%s) RETURNING *",
                        (data.code,data.edition,data.chapter_no)).fetchone()


def chapter(conn,code,*,lock=False,phase=None):
    query="SELECT * FROM source_chapters WHERE code=%s"+(" FOR UPDATE" if lock else " FOR SHARE")
    row=conn.execute(query,(code,)).fetchone()
    if row is None:
        raise DomainError(404,"Audiobook chapter not registered")
    if phase is not None and row["phase"]!=phase:
        raise DomainError(409,f"Audiobook chapter must be {phase}")
    return row
