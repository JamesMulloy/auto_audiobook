"""Read-only recording preflight shared by the desktop and assistant."""

from . import audio, db

_LIMIT = 50


def check_book(book: str, chapter: str = "") -> dict:
    """Count lines in script order and surface recording blockers before warnings."""
    counts = dict(
        total=0, ready=0, unrecorded=0, damaged=0, locked_damaged=0, unavailable=0, unknown=0, review=0
    )
    blockers, warnings = [], []
    checked = {}
    available = None
    with db.db() as con:
        con.execute("BEGIN")
        db.one(con, "SELECT id FROM books WHERE id=?", book)
        if chapter:
            db.one(con, "SELECT id FROM chapters WHERE book=? AND id=?", book, chapter)
        solo = db.is_solo(con, book)
        lines = con.execute(
            """SELECT l.id AS line, l.chapter, c.idx AS number, l.idx, l.speaker,
                      l.kind, l.audio, l.locked, l.review<>'' AS review, l.issue<>'' AS issue,
                      a.name AS role, a.voice
               FROM chapters c JOIN lines l ON l.chapter=c.id
               LEFT JOIN actors a ON a.book=c.book
                    AND a.name=CASE WHEN ? THEN 'Narrator' ELSE l.speaker END
               WHERE c.book=? AND (?='' OR c.id=?)
               ORDER BY c.idx,c.rowid,l.idx,l.rowid""",
            (solo, book, chapter, chapter),
        )
        for line in lines:
            counts["total"] += 1
            if line["kind"] == "silence":
                counts["ready"] += 1
                continue

            reasons = []
            blocking = False
            name = line["audio"]
            if name and name not in checked:
                checked[name] = audio.take_duration(name) is not None
            if name and checked[name]:
                counts["ready"] += 1
            else:
                counts["damaged" if name or line["locked"] else "unrecorded"] += 1
                if line["locked"]:
                    counts["locked_damaged"] += 1
                    blocking = True
                    reasons.append("Unlock the missing or damaged take before recording")
                elif name:
                    reasons.append("Record the missing or damaged take again")
                if available is None:
                    available = {v["id"] for v in audio.catalog() if v["available"]}
                if line["voice"] not in available:
                    counts["unavailable"] += 1
                    blocking = True
                    reasons.append("Narrator voice unavailable" if solo else "Voice unavailable")

            if not solo and (line["role"] or "").strip().casefold() in ("", "unknown"):
                counts["unknown"] += 1
                reasons.append("Identify the speaker")
            if line["review"] or line["issue"]:
                counts["review"] += 1
                if line["review"]:
                    reasons.append("Review the script line")
                if line["issue"]:
                    reasons.append("Check the recording")

            bucket = blockers if blocking else warnings
            if reasons and len(bucket) < _LIMIT:
                location = {k: line[k] for k in ("line", "chapter", "number", "idx", "speaker")}
                bucket.append(dict(**location, reason=". ".join(reasons) + ".", blocking=blocking))

    return dict(**counts, issues=(blockers + warnings)[:_LIMIT], blocked=bool(blockers))
