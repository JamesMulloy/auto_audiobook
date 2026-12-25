"""Find short cast auditions without reading audio or changing the script."""

from collections import deque
from heapq import nlargest
from itertools import groupby
from operator import itemgetter

from . import db


def _best_window(window, solo):
    """Score each possible end once, retaining only the best for this start."""
    if window[0]["kind"] == "silence":
        return None
    previous = None
    changes = chars = uncertain = 0
    narration = False
    best = None
    for count, line in enumerate(window, 1):
        if line["kind"] == "silence":
            continue
        if not line["text"].strip():
            break
        chars += len(line["text"])
        if chars > 3000:
            break
        if solo:
            # All lines use one voice, regardless of attribution or confidence.
            score = (0, True, -abs(chars - 320))
            if best is None or score > best[0]:
                best = score, count, 0
            continue
        speaker = line["speaker"]
        if speaker == "Narrator":
            narration = True
        elif speaker != "Unknown":
            if previous and speaker != previous:
                changes += 1
            previous = speaker
        if speaker == "Unknown" or line["review"] or line["confidence"] < 0.8:
            uncertain += 1

        # Count exchanges across attribution tags. Beyond three changes prefer
        # a compact reading, leaving room for a short narrative lead-in.
        tier = 2 if changes else int(narration and previous is not None)
        quality = (
            140 * min(changes, 3)
            + 55 * narration
            - 180 * uncertain
            - abs(chars - 320) // 4
            - max(0, chars - 600)
            - 3 * count
        )
        score = (tier, not uncertain, quality)
        if best is None or score > best[0]:
            best = score, count, uncertain
    if not best:
        return None
    score, count, uncertain = best
    return score, list(window)[:count], uncertain


def _candidates(rows, solo):
    for _, group in groupby(rows, itemgetter("chapter", "scene")):
        window = deque()
        for line in group:
            window.append(line)
            if len(window) == 12:
                if candidate := _best_window(window, solo):
                    yield candidate
                window.popleft()
        while window:
            if candidate := _best_window(window, solo):
                yield candidate
            window.popleft()


def _describe(lines, tier, uncertain):
    first = lines[0]
    spoken = [line for line in lines if line["kind"] != "silence"]
    speakers = list(dict.fromkeys(line["speaker"] for line in spoken))
    excerpt = " ".join(" ".join(line["text"].split()) for line in spoken)
    if tier == 2:
        reason = "Listen for distinct character voices as the speakers trade lines."
    elif tier == 1:
        reason = "Check the transition between narration and character speech."
    else:
        reason = "Listen for natural phrasing and pacing in a single voice."
    if uncertain:
        reason += " Check the speaker assignments before recording."
    return dict(
        first_line=first["id"],
        chapter=first["chapter"],
        number=first["number"],
        idx=first["idx"],
        count=len(lines),
        speakers=speakers,
        excerpt=excerpt if len(excerpt) <= 180 else excerpt[:179].rstrip() + "…",
        reason=reason,
    )


def suggest_scenes(book: str, chapter: str = "") -> dict:
    """Return up to three disjoint audition passages, strongest first."""
    with db.db() as con:
        con.execute("BEGIN")
        db.one(con, "SELECT id FROM books WHERE id=?", book)
        solo = db.is_solo(con, book)
        if chapter:
            db.one(con, "SELECT id FROM chapters WHERE book=? AND id=?", book, chapter)
        rows = con.execute(
            """SELECT c.idx AS number,l.id,l.chapter,l.idx,l.scene,l.kind,l.speaker,
                      l.text,l.confidence,l.review
               FROM chapters c JOIN lines l ON l.chapter=c.id
               WHERE c.book=? AND (?='' OR c.id=?)
               ORDER BY c.idx,c.rowid,l.idx,l.rowid""",
            (book, chapter, chapter),
        )
        # Only 23 possible starts can overlap a 12-line selection. Keep
        # enough for two rounds of exclusions, even in a very long book.
        ranked = nlargest(47, _candidates(rows, solo), key=itemgetter(0))

    picks = []
    used = set()
    has_cast = any(score[0] for score, _, _ in ranked)
    for (tier, _, _), lines, uncertain in ranked:
        if has_cast and not tier:
            break
        if any(line["id"] in used for line in lines):
            continue
        scene = _describe(lines, tier, uncertain)
        if any(scene["excerpt"] == pick["excerpt"] for pick in picks):
            continue
        picks.append(scene)
        used.update(line["id"] for line in lines)
        if len(picks) == 3:
            break
    return {"scenes": picks}
