"""Bounded reads of the editable script."""

from operator import itemgetter

from . import db

MAX_CHARS = 24_000
MAX_LINES = 100
MAX_CONTEXT = 5

_SELECT = """SELECT c.rowid AS chapter_order, c.idx AS number, c.title,
    l.rowid AS line_order, l.id, l.chapter, l.idx, l.speaker, l.text,
    l.kind, l.scene, l.emotion, l.delivery, l.review, l.issue, l.locked, l.manual"""
_FROM = " FROM chapters c JOIN lines l ON l.chapter=c.id WHERE c.book=?"


def _neighbors(con, book, line, context):
    for comparison, direction in (("<", "DESC"), (">", "ASC")):
        sql = (
            _SELECT
            + _FROM
            + f"""
            AND c.id=? AND (l.idx,l.rowid) {comparison} (?,?)
            ORDER BY l.idx {direction}, l.rowid {direction} LIMIT ?"""
        )
        yield from con.execute(sql, (book, line["chapter"], line["idx"], line["line_order"], context))


_order = itemgetter("number", "chapter_order", "idx", "line_order")


def read_passage(
    book: str,
    chapter: str = "",
    speaker: str = "",
    query: str = "",
    offset: int = 0,
    limit: int = 30,
    context: int = 0,
    flagged: bool = False,
    line: str = "",
) -> dict:
    """Read current lines in book order. Combine chapter ID, exact line ID,
    speaker name, literal substring and review/recording flags. Speaker and
    substring filters are case insensitive. Use line with context to inspect a finding.
    Offset and total count matches only. Follow next_offset until null.
    Up to 100 lines and 24,000 script characters per page. Context adds up to
    five neighbors on each side within the chapter as space permits. Only this
    page's selected matches have match=true.
    """
    if not all(isinstance(value, str) for value in (book, chapter, speaker, query, line)):
        raise ValueError("Book, chapter, speaker, query and line must be strings.")
    if type(flagged) is not bool or any(type(n) is not int for n in (offset, limit, context)):
        raise ValueError("Use integer pagination values and a boolean flagged filter.")
    if offset < 0 or limit < 1 or context < 0:
        raise ValueError("Offset and context must be nonnegative and limit must be positive.")
    limit = min(limit, MAX_LINES)
    context = min(context, MAX_CONTEXT)
    with db.db() as con:
        con.execute("BEGIN")
        db.one(con, "SELECT id FROM books WHERE id=?", book)
        where = _FROM
        args = [book]
        if line:
            where += " AND l.id=?"
            args.append(line)
            db.one(con, "SELECT l.id" + where, *args)
        if chapter:
            db.one(con, "SELECT id FROM chapters WHERE id=? AND book=?", chapter, book)
            where += " AND c.id=?"
            args.append(chapter)
        con.create_function("casefold", 1, lambda value: (value or "").casefold())
        if speaker:
            where += " AND casefold(l.speaker)=?"
            args.append(speaker.casefold())
        if query:
            where += " AND instr(casefold(l.text),?)>0"
            args.append(query.casefold())
        if flagged:
            where += " AND (l.review<>'' OR l.issue<>'')"

        total = con.execute("SELECT count(*)" + where, args).fetchone()[0]
        if offset >= total:
            return dict(total=total, lines=[], next_offset=None)
        sql = _SELECT + where + " ORDER BY c.idx,c.rowid,l.idx,l.rowid LIMIT ? OFFSET ?"
        lines = {}
        remaining = MAX_CHARS
        for row in con.execute(sql, (*args, limit, offset)):
            size = len(row["text"] or "")
            if size > remaining:
                if not lines:
                    raise ValueError(
                        "This script line exceeds 24,000 characters. Split it before reading."
                    )
                break
            lines[row["id"]] = dict(row, match=True)
            remaining -= size

        end = offset + len(lines)
        if context:
            for match in list(lines.values()):
                if len(lines) >= MAX_LINES or not remaining:
                    break
                for row in _neighbors(con, book, match, context):
                    if row["id"] in lines:
                        continue
                    size = len(row["text"] or "")
                    if size <= remaining:
                        lines[row["id"]] = dict(row, match=False)
                        remaining -= size
                        if len(lines) >= MAX_LINES:
                            break
        ordered = sorted(lines.values(), key=_order)
        for item in ordered:
            del item["chapter_order"], item["line_order"]
        return dict(total=total, lines=ordered, next_offset=end if end < total else None)
