import logging
from threading import Event

from sqlalchemy.exc import SQLAlchemyError

from app.db import execute, one
from app.reports.file_storage import FileUnavailable, InvalidFile

logger = logging.getLogger(__name__)


def process_one(engine, storage) -> bool:
    with engine.begin() as db:
        row = one(db, "SELECT * FROM reports.claim_file()")
        if row is None:
            return False
        pages, failure, retry = 0, None, False
        try:
            if row["phase"] == "staging":
                failure = "interrupted"
            elif row["phase"] == "cleanup":
                storage.delete(row)
            else:
                key = storage.key(row)
                original = storage.read(row, key, "original")
                pages, preview = storage.parser(original, row["media_type"])
                storage.write(row, key, "preview", preview)
        except InvalidFile:
            failure = "invalid"
        except FileUnavailable:
            failure, retry = "processing", True
            logger.error("file job dependency failed attachment=%s attempt=%s phase=%s",
                         row["id"], row["attempts"] + 1, row["phase"])
        execute(db, "SELECT reports.finish_file(:id, :pages, :failure, :retry)",
                id=row["id"], pages=pages, failure=failure, retry=retry)
        return True


def process_queue(engine, storage, stop: Event):
    while not stop.is_set():
        try:
            if process_one(engine, storage):
                continue
        except SQLAlchemyError:
            logger.error("file job database unavailable")
        stop.wait(2)
