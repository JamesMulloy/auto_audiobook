"""Production notes stay with the book even when a role is removed."""

from time import time

from .db import add, change, db, one, rows, uid

MAX_NOTES = 200


def get_notes(book: str) -> list[dict]:
    with db() as con:
        one(con, "SELECT id FROM books WHERE id=?", book)
        return rows(
            con,
            """SELECT id,book,coalesce(actor,'') AS actor,title,body,updated
               FROM notes WHERE book=? ORDER BY updated DESC,rowid DESC""",
            book,
        )


def save_note(book: str, title: str, body: str, actor: str = "", note_id: str = "") -> dict:
    if len(title) > 120:
        raise ValueError("Keep the note title to 120 characters or fewer.")
    if not body.strip() or len(body) > 4000:
        raise ValueError("Enter a note of 1 to 4000 characters.")

    with db() as con:
        # Serialize the limit and ownership checks with the write.
        con.execute("BEGIN IMMEDIATE")
        one(con, "SELECT id FROM books WHERE id=?", book)
        if actor:
            one(con, "SELECT id FROM actors WHERE book=? AND id=?", book, actor)
        data = dict(actor=actor or None, title=title, body=body, updated=time())
        if note_id:
            one(con, "SELECT id FROM notes WHERE book=? AND id=?", book, note_id)
            change(con, "notes", note_id, data)
        else:
            count = con.execute("SELECT count(*) FROM notes WHERE book=?", (book,)).fetchone()[0]
            if count >= MAX_NOTES:
                raise ValueError(f"A book can have up to {MAX_NOTES} notes.")
            note_id = uid()
            add(con, "notes", dict(id=note_id, book=book, **data))
        return {**data, "id": note_id, "book": book, "actor": actor}


def delete_note(book: str, note_id: str) -> None:
    with db() as con:
        result = con.execute("DELETE FROM notes WHERE book=? AND id=?", (book, note_id))
        if not result.rowcount:
            raise ValueError("That note is no longer in this book.")
