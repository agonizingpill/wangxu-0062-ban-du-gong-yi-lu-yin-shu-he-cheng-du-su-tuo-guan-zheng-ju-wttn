"""Reference sequences from a separately reviewed recording of the same edition."""
from typing import Annotated
from pydantic import BaseModel, Field
from domain import edition_catalog as cat


class ReferenceInput(BaseModel):
    code:cat.Code
    edition:cat.Code
    rate_words_sec:list[Annotated[float,Field(gt=0,le=18)]]=Field(min_length=10,max_length=100)


def add(conn,data):
    return conn.execute(
        "INSERT INTO audited_reference_takes(code,edition,rate_words_sec) VALUES (%s,%s,%s) RETURNING *",
        (data.code,data.edition,data.rate_words_sec),
    ).fetchone()


def observations(conn,edition):
    return conn.execute(
        "SELECT code,rate_words_sec FROM audited_reference_takes WHERE edition=%s ORDER BY code LIMIT 80",
        (edition,),
    ).fetchall()
