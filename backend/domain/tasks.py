"""Run a robust audio timing inspection on the worker."""
from core.errors import DomainError
from domain.chapter_review import execute


def run(conn,kind,payload):
    if kind=="screen_audio_timing":
        return execute(conn,payload["code"])
    raise DomainError(422,"Unknown reading timing task")
