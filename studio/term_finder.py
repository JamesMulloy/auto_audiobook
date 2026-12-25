"""Find possible pronunciation entries in the editable script."""

import re
from unicodedata import normalize

from . import db
from .pronunciation import Lexicon

_PAGE = 20
_TOKEN = re.compile(
    r"\b(?:[^\W\d_]\.){2,}|\b[^\W\d_](?:[^\W_]|[\u0300-\u036f])*"
    r"(?:['’‐‑-](?:[^\W_]|[\u0300-\u036f])+)*(?!\w)"
)
_LABEL = re.compile(
    r"^\s*(?:chapter|part|book|section|volume|act|scene)\s+"
    r"(?:\d+|[ivxlcdm]+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"\w+teen|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)"
    r"(?:[- ](?:one|two|three|four|five|six|seven|eight|nine))?)\b",
    re.I,
)
_COMMON = set(
    """the a an and but or nor so for yet as at by from in into of on to with without
    about after before when while until if then there here now just still again once
    because although since however another more than said also too both much
    suddenly finally later soon meanwhile perhaps maybe even only all each every some
    any no yes not never nothing something everything one two three first last next
    this that these those it its it's he she they we you his her their our your my me
    him them us i i'm i'll i've i'd he's she's don't didn't can't that's you're we're
    what where why how who which whose is was were are be been do did does have had
    has will would could should can must may well oh ah hey please look come go wait
    mr mrs ms dr sir chapter part book section volume act scene prologue epilogue
    introduction contents end""".split()
)


def _key(word):
    return normalize("NFC", word).casefold().replace("’", "'")


def _candidates(line, lexicon, known):
    text = line["text"]
    label = _LABEL.match(text)
    # Skip even individual components of an already covered phrase.
    spans = iter(sorted((start, end) for start, end, _ in lexicon.matches(line)))
    span = next(spans, None)
    previous = 0
    for match in _TOKEN.finditer(text, label.end() if label else 0):
        start, end = match.span()
        prior = previous
        previous = end
        word = match.group()
        if not word[0].isupper() or len(word) > 150:
            continue
        if word.endswith(("'s", "’s")):
            word = word[:-2]
        key = _key(word)
        if len(word) < 2 or key in _COMMON or key in known:
            continue
        while span and span[1] <= start:
            span = next(spans, None)
        if span and span[0] < end:
            continue
        if word.isupper():
            if len(word) > 12 or re.fullmatch(r"[IVXLCDM]+", word):
                continue
            reason = "Possible acronym"
        elif not word.isascii() or not word.isalpha() or not word.istitle():
            reason = "Distinctive spelling"
        elif prior and not re.search(r"[.!?…。！？\n]", text[prior:start]):
            reason = "Capitalized within a sentence"
        else:
            reason = ""
        yield key, word, reason, start


def find_terms(book: str, offset: int = 0) -> dict:
    """Return up to 20 possible pronunciations to review, most frequent first.

    Counts include only uncovered occurrences. Line and chapter are IDs for
    the first example. Follow next_offset until null.
    """
    if not isinstance(book, str):
        raise ValueError("Book must be a string.")
    if type(offset) is not int or offset < 0:
        raise ValueError("Offset must be a nonnegative integer.")
    found = {}
    with db.db() as con:
        con.execute("BEGIN")
        info = db.one(con, "SELECT id,series FROM books WHERE id=?", book)
        entries = db.dictionary(con, info)
        lexicon = Lexicon(entries)
        known = {_key(e["word"]) for e in entries if not e["actor"] and not e["line"]}
        rows = con.execute(
            """SELECT l.id,l.chapter,l.text,l.speaker FROM chapters c
            JOIN lines l ON l.chapter=c.id WHERE c.book=? AND l.kind!='silence'
            ORDER BY c.idx,c.rowid,l.idx,l.rowid""",
            (book,),
        )
        for row in rows:
            line = dict(row)
            for key, word, reason, start in _candidates(line, lexicon, known):
                if key in found:
                    term = found[key]
                    term["count"] += 1
                    if not term["reason"]:
                        term["reason"] = "Recurring capitalized word"
                    continue
                left = max(0, start - min(60, (180 - len(word)) // 2))
                found[key] = dict(
                    word=word,
                    count=1,
                    reason=reason,
                    example=line["text"][left : left + 180],
                    line=line["id"],
                    chapter=line["chapter"],
                )
    # Stable ties preserve first appearance in script order.
    terms = sorted((t for t in found.values() if t["reason"]), key=lambda t: -t["count"])
    end = offset + _PAGE
    return dict(
        total=len(terms), next_offset=end if end < len(terms) else None, terms=terms[offset:end]
    )
