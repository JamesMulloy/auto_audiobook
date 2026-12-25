"""Apply reviewed speaker corrections without creating cast members or rewriting prose."""

from pydantic import BaseModel

from .db import change, db, one, rows, touch


class Attribution(BaseModel, extra="forbid"):
    line: str
    speaker: str
    expected_speaker: str


def _resolve(cast, speaker):
    matches = cast.get(speaker.strip().casefold(), set())
    if len(matches) != 1:
        raise ValueError(f"Choose a unique speaker from this book's cast for {speaker!r}.")
    return next(iter(matches))


def _plan(con, book, changes):
    if not 1 <= len(changes) <= 50:
        raise ValueError("Specify between 1 and 50 lines.")
    if len({item.line for item in changes}) != len(changes):
        raise ValueError("Specify each line only once.")

    cast = {}
    for actor in rows(con, "SELECT name, aliases FROM actors WHERE book=?", book):
        for name in (actor["name"], *actor["aliases"].split(",")):
            if key := name.strip().casefold():
                cast.setdefault(key, set()).add(actor["name"])
    plan = []
    for item in changes:
        line = one(
            con,
            """SELECT l.speaker, l.kind, l.locked, l.manual, l.idx, l.text, c.idx AS number FROM lines l
            JOIN chapters c ON c.id=l.chapter WHERE c.book=? AND l.id=?""",
            book,
            item.line,
        )
        if line["locked"] or line["manual"]:
            raise ValueError(f"Line {item.line} is locked or manually edited.")
        if line["kind"] in ("silence", "heading"):
            raise ValueError(f"Cannot assign a speaker to {line['kind']} on line {item.line}.")
        if _resolve(cast, item.expected_speaker) != line["speaker"]:
            raise ValueError(f"The speaker on line {item.line} has changed. Review the line again.")
        speaker = _resolve(cast, item.speaker)
        if speaker != line["speaker"]:
            plan.append(
                dict(
                    line=item.line,
                    before=line["speaker"],
                    after=speaker,
                    number=line["number"],
                    idx=line["idx"],
                    text=line["text"],
                )
            )
    return plan


def preview(book: str, changes: list[Attribution]) -> list[dict]:
    with db() as con:
        return _plan(con, book, changes)


def assign_speakers(book: str, changes: list[Attribution], approved=None) -> dict:
    """Recheck the reviewed lines and apply the entire batch in a single transaction."""
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        plan = _plan(con, book, changes)
        if approved is not None and approved != plan:
            raise ValueError("The script has changed. Review these lines again.")
        for item in plan:
            change(
                con,
                "lines",
                item["line"],
                dict(
                    speaker=item["after"],
                    manual=1,
                    review="",
                    confidence=1,
                    audio="",
                    seconds=0,
                    issue="",
                ),
            )
        if plan:
            touch(con, book)
    return {"changes": len(plan)}
