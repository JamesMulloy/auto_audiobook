"""Read-only casting priorities based on the book's attributed dialogue."""

from . import db

_PAGE = 6
_LENGTH = 180
_DIALOGUE = """
    FROM chapters c JOIN lines l ON l.chapter=c.id
    JOIN actors a ON a.book=c.book AND a.name=l.speaker
    WHERE c.book=? AND l.kind='dialogue' AND a.name<>'Narrator'
      AND trim(l.text, char(9,10,13,32))<>''
"""


def _passages(lines):
    """Prefer clear attributions and complete lines, then contrast the second reading."""

    def quality(line, reference=None):
        return (
            not line["needs_review"],
            len(line["text"]) >= 25 and not line.get("truncated"),
            reference is not None
            and (line["emotion"] != reference["emotion"] or line["delivery"] != reference["delivery"]),
            reference is not None and line["chapter"] != reference["chapter"],
            -abs(len(line["text"]) - 100),
        )

    first = max(lines, key=quality)
    others = (line for line in lines if line["text"].casefold() != first["text"].casefold())
    second = max(others, key=lambda line: quality(line, first), default=None)
    return [first, second] if second else [first]


def _reason(role):
    samples = role["passages"]
    if any(p["needs_review"] for p in samples):
        return "Check the flagged speaker assignments before auditioning."
    if len({(p["emotion"], p["delivery"]) for p in samples}) > 1:
        return "Compare how the voice handles the two contrasting readings."
    if role["chapters"] > 1:
        return f"Check voice consistency across {role['chapters']} chapters."
    if role["dialogue_lines"] == 1:
        return "One line only. Check that the voice stands out in the scene."
    return f"Test the pacing of the {role['dialogue_lines']} lines in chapter {role['first_chapter']}."


def casting_brief(book: str, offset: int = 0) -> dict:
    """Rank named roles by dialogue lines, breaking ties by text length and name."""
    if offset < 0:
        raise ValueError("Offset must be nonnegative.")
    with db.db() as con:
        con.execute("BEGIN")
        db.one(con, "SELECT id FROM books WHERE id=?", book)
        ranked = db.rows(
            con,
            """SELECT a.id AS actor_id,a.name,a.voice,count(*) AS dialogue_lines,
                      sum(length(l.text)) AS dialogue_chars,count(distinct c.id) AS chapters,
                      min(c.idx) AS first_chapter,max(c.idx) AS last_chapter,
                      sum(CASE WHEN l.review<>'' THEN 1 ELSE 0 END) AS review_lines"""
            + _DIALOGUE
            + " GROUP BY a.id ORDER BY dialogue_lines DESC,dialogue_chars DESC,a.name",
            book,
        )
        unknown = 0
        roles = []
        for role in ranked:
            if role["name"].casefold() == "unknown":
                unknown = role["dialogue_lines"]
            else:
                roles.append(role)

        page = roles[offset : offset + _PAGE]
        for rank, role in enumerate(page, offset + 1):
            lines = db.rows(
                con,
                """SELECT l.id AS line_id,c.id AS chapter_id,c.idx AS chapter,
                          substr(l.text,1,?) AS text,substr(l.emotion,1,40) AS emotion,
                          substr(l.delivery,1,40) AS delivery,l.review<>'' AS needs_review"""
                + _DIALOGUE
                + " AND a.id=? ORDER BY c.idx,l.idx,l.id",
                _LENGTH + 1,
                book,
                role["actor_id"],
            )
            for line in lines:
                line["needs_review"] = bool(line["needs_review"])
                if len(line["text"]) > _LENGTH:
                    excerpt = line["text"][:_LENGTH]
                    prefix = excerpt.rpartition(" ")[0]
                    line["text"] = prefix if len(prefix) >= 25 else excerpt
                    line["truncated"] = True
            role["rank"] = rank
            role["passages"] = _passages(lines)
            role["why"] = _reason(role)
    end = offset + len(page)
    return dict(
        book=book,
        total=len(roles),
        unknown_dialogue_lines=unknown,
        roles=page,
        next_offset=end if end < len(roles) else None,
    )
