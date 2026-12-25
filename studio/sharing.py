"""Per-connection manuscript access for interactive and unattended clients."""

import re
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar

from . import db

connection = ContextVar("folio_connection", default="")
unattended = ContextVar("folio_unattended", default=False)
_lock = threading.RLock()
_until: dict[tuple[str, str], float] = {}


def current() -> str:
    client = connection.get()
    if not re.fullmatch("[a-f0-9]{32}", client):
        raise ValueError("Reconnect your chat app to the latest Folio server.")
    return client


def owner() -> tuple[bool, str]:
    """Job ownership includes the capability used to launch it."""
    return unattended.get(), connection.get()


def grant(book: str, client: str):
    with _lock:
        _until[book, client] = time.monotonic() + 3600


def allowed(book: str, client: str | None = None) -> bool:
    if unattended.get():
        if client is not None and client != current():
            return False
        with db.db() as con:
            return (
                con.execute("SELECT 1 FROM books WHERE id=? AND archived=0", (book,)).fetchone()
                is not None
            )
    with _lock:
        return _until.get((book, client or connection.get()), 0) > time.monotonic()


def require(book: str, client: str | None = None):
    if not allowed(book, client):
        if unattended.get():
            raise ValueError("Choose an active book in the library.")
        raise ValueError("Use request_book_access first. The listener must approve in Folio.")


@contextmanager
def writing(book, client=None):
    """A revoke must finish either before the access check or after the local commit."""
    with _lock:
        require(book, client)
        yield


def revoke(book: str):
    with _lock:
        for key in list(_until):
            if key[0] == book:
                del _until[key]


def active() -> list[dict]:
    """The window can revoke all connections to a book. Never disclose their tokens."""
    latest = {}
    with _lock:
        now = time.monotonic()
        for key, until in list(_until.items()):
            if until <= now:
                del _until[key]
                continue
            book = key[0]
            latest[book] = max(latest.get(book, 0), until)
    if not latest:
        return []
    with db.db() as con:
        return [
            dict(book=book, title=row[0], expires=time.time() + until - now)
            for book, until in latest.items()
            if (row := con.execute("SELECT title FROM books WHERE id=?", (book,)).fetchone())
        ]
