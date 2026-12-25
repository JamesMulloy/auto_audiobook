"""Editorial changes invalidate only recordings that depend on them."""

import re
from collections import Counter, defaultdict
from itertools import chain
from typing import Literal

from pydantic import BaseModel, Field

from .db import (
    actor_for,
    add,
    change,
    db,
    dictionary,
    invalidate,
    is_solo,
    one,
    rows,
    set_preference,
    touch,
    uid,
)
from .pronunciation import Lexicon, _fold


class BookDetails(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    author: str = Field(default="", max_length=250)
    series: str = Field(default="", max_length=200)
    language: str = Field(default="English", max_length=60)


def details(book, item):
    with db() as con:
        old = one(con, "SELECT * FROM books WHERE id=?", book)
        if not item.title.strip():
            raise ValueError("Give the book a title.")
        if item.language != old["language"] or item.series != old["series"]:
            invalidate(con, book)
        change(con, "books", book, item.model_dump())
        touch(con, book)


class Actor(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    voice: str = Field(min_length=1, max_length=400)
    aliases: str = Field(default="", max_length=500)
    direction: str = Field(default="", max_length=500)
    rate: float = Field(default=1, ge=0.7, le=1.4)


class Part(BaseModel, extra="forbid"):
    speaker: str = Field(min_length=1, max_length=100)
    create: bool = False
    voice: str | None = Field(default=None, min_length=1, max_length=400)
    rate: float | None = Field(default=None, ge=0.7, le=1.4)
    direction: str | None = Field(default=None, max_length=500)


def _narrator(con, book):
    return one(con, "SELECT * FROM actors WHERE book=? AND name='Narrator'", book)


def _switch_mode(con, book, solo, narrator):
    # Only roles that differ from the solo performance need fresh takes in either direction.
    invalidate(
        con,
        book,
        """speaker IN (SELECT name FROM actors WHERE book=? AND
        (voice<>? OR rate<>? OR direction<>?))""",
        book,
        narrator["voice"],
        narrator["rate"],
        narrator["direction"],
    )
    set_preference(con, "solo:" + book, "1" if solo else "")


def set_solo(book, solo):
    with db() as con:
        narrator = _narrator(con, book)
        if is_solo(con, book) != solo:
            _switch_mode(con, book, solo, narrator)
            touch(con, book)


def performance(book: str, parts: list[Part], solo: bool | None = None) -> None:
    """Apply a cast and mode together, keeping takes whose effective settings are unchanged."""
    from . import audio

    if not parts and solo is None:
        raise ValueError("Choose a narration mode or change at least one speaking part.")
    edits = {}
    new_roles = {}
    for part in parts:
        name = part.speaker.strip().casefold()
        if name in edits or name in new_roles:
            raise ValueError(f"Specify {part.speaker} only once.")
        fields = part.model_dump(exclude={"speaker", "create"}, exclude_none=True)
        if part.create:
            if not name or not part.voice or name in {"narrator", "unknown"}:
                raise ValueError("Choose a new character name and an available voice.")
            new_roles[name] = Actor(name=part.speaker.strip(), **fields)
            continue
        if not fields:
            raise ValueError("Set a voice, rate or direction for each speaking part.")
        edits[name] = fields

    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        voices = {part.voice for part in parts if part.voice is not None}
        if voices and not voices <= {v["id"] for v in audio.catalog() if v["available"]}:
            raise ValueError("Choose an available voice from the voice library.")
        actors = {a["name"].casefold(): a for a in rows(con, "SELECT * FROM actors WHERE book=?", book)}
        if "narrator" not in actors:
            raise ValueError("That book is no longer in the library.")
        aliases = {
            alias.strip().casefold() for a in actors.values() for alias in a["aliases"].split(",")
        }
        for name, role in new_roles.items():
            if name in actors or name in aliases:
                raise ValueError(f"{role.name!r} already exists as a name or alias. Check the cast.")
            add(con, "actors", dict(id=uid(), book=book, **role.model_dump()))
        for name in edits:
            if name not in actors:
                raise ValueError(f"No speaker named {name!r} in this book's cast.")

        was_solo = is_solo(con, book)
        now_solo = was_solo if solo is None else solo
        changed = was_solo != now_solo or bool(new_roles)
        narrator = actors["narrator"]
        # Compare the old cast to the new solo voice, or the old solo voice to the new cast.
        if not was_solo and now_solo:
            _switch_mode(con, book, True, narrator | edits.get("narrator", {}))
        for name, fields in edits.items():
            actor = actors[name]
            if all(actor[k] == v for k, v in fields.items()):
                continue
            if not was_solo and not now_solo:
                invalidate(con, book, "speaker=?", actor["name"])
            elif was_solo and now_solo and name == "narrator":
                invalidate(con, book)
            change(con, "actors", actor["id"], fields)
            changed = True
        if was_solo and not now_solo:
            _switch_mode(con, book, False, narrator)
        if changed:
            touch(con, book)


def cast(book, actor, fields):
    with db() as con:
        item = fields.model_dump()
        name = fields.name.strip()
        if not name:
            raise ValueError("Enter a character name.")
        item["name"] = name
        names = [name, *[alias.strip() for alias in item["aliases"].split(",") if alias.strip()]]
        for a in rows(con, "SELECT name,aliases FROM actors WHERE book=? AND id<>?", book, actor):
            if {n.casefold() for n in names} & {
                n.strip().casefold() for n in [a["name"], *a["aliases"].split(",")]
            }:
                raise ValueError(
                    f"A name or alias already belongs to {a['name']}. Use Merge for duplicate characters."
                )
        if actor:
            old = one(con, "SELECT * FROM actors WHERE book=? AND id=?", book, actor)
            if any(item[k] != old[k] for k in ("voice", "rate", "direction")):
                if not is_solo(con, book):
                    invalidate(con, book, "speaker=?", old["name"])
                elif old["name"] == "Narrator":
                    invalidate(con, book)
            if name != old["name"]:
                if old["name"] in ("Unknown", "Narrator"):
                    raise ValueError("Use another character for this role.")
                con.execute(
                    "UPDATE lines SET speaker=? WHERE speaker=? AND chapter IN (SELECT id FROM chapters WHERE book=?)",
                    (name, old["name"], book),
                )
                con.execute(
                    "UPDATE words SET actor=? WHERE owner=? AND scope='actor' AND actor=?",
                    (name, book, old["name"]),
                )
            change(con, "actors", actor, item)
        else:
            add(con, "actors", dict(**item, id=uid(), book=book))
        touch(con, book)


def merge(book, actor, target):
    with db() as con:
        old = one(con, "SELECT * FROM actors WHERE book=? AND id=?", book, actor)
        new = one(con, "SELECT * FROM actors WHERE book=? AND id=?", book, target)
        if old["name"] in ("Narrator", "Unknown") or actor == target:
            raise ValueError("Choose a character to combine with another role.")
        invalidate(con, book, "speaker=?", old["name"])
        con.execute(
            "UPDATE lines SET speaker=?, manual=1 WHERE speaker=? AND chapter IN (SELECT id FROM chapters WHERE book=?)",
            (new["name"], old["name"], book),
        )
        con.execute(
            "UPDATE words SET actor=? WHERE owner=? AND scope='actor' AND actor=?",
            (new["name"], book, old["name"]),
        )
        change(
            con,
            "actors",
            target,
            dict(aliases=", ".join(i for i in [new["aliases"], old["name"], old["aliases"]] if i)),
        )
        con.execute("UPDATE notes SET actor=? WHERE book=? AND actor=?", (target, book, actor))
        con.execute("DELETE FROM actors WHERE id=?", (actor,))
        touch(con, book)


def recast(book, voices, keep_narrator):
    """Assign voices in order of speaking frequency. Keep saved locked files."""
    with db() as con:
        solo_narrator = _narrator(con, book) if is_solo(con, book) else None
        actors = rows(
            con,
            """SELECT a.*,count(*) AS frequency FROM actors a JOIN chapters c ON c.book=a.book
            JOIN lines l ON l.chapter=c.id AND l.speaker=a.name WHERE a.book=?
            GROUP BY a.id ORDER BY a.name='Narrator' DESC, frequency DESC, a.name""",
            book,
        )
        changed = 0
        index = 0
        for a in actors:
            if keep_narrator and a["name"] == "Narrator":
                continue
            voice = voices[index % len(voices)]
            index += 1
            if a["voice"] != voice:
                if not solo_narrator:
                    invalidate(con, book, "speaker=?", a["name"])
                change(con, "actors", a["id"], dict(voice=voice))
                changed += 1
        if solo_narrator:
            _switch_mode(con, book, False, solo_narrator)
        touch(con, book)
    return changed


class LineEdit(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=3000)
    speaker: str | None = Field(default=None, max_length=100)
    kind: str | None = Field(default=None, max_length=50)
    emotion: str | None = Field(default=None, max_length=60)
    delivery: str | None = Field(default=None, max_length=60)
    speed: float | None = Field(default=None, ge=0.7, le=1.4)
    before: int | None = Field(default=None, ge=0, le=10000)
    pause: int | None = Field(default=None, ge=0, le=10000)
    locked: bool | None = None
    approve: bool = False


def edit(line_id, edit):
    with db() as con:
        line = one(
            con,
            "SELECT l.*,c.book FROM lines l JOIN chapters c ON c.id=l.chapter WHERE l.id=?",
            line_id,
        )
        fields = {
            k: v
            for k, v in edit.model_dump(exclude_none=True, exclude={"approve"}).items()
            if line[k] != v
        }
        if line["locked"] and fields and fields.get("locked", True):
            raise ValueError("Unlock this performance to edit it.")
        if fields.get("locked") and not line["audio"]:
            raise ValueError("Record the line before locking it.")
        if "text" in fields and not fields["text"].strip():
            raise ValueError("Use Silence to skip a passage.")
        if "speaker" in fields:
            fields["speaker"] = actor_for(con, line["book"], fields["speaker"])
        if set(fields) & {"text", "speaker", "kind", "delivery", "emotion", "speed"}:
            fields.update(audio="", seconds=0, issue="")
        if edit.approve:
            fields.update(review="", issue="", confidence=1)
        if set(fields) - {"locked"}:
            fields["manual"] = 1
        change(con, "lines", line_id, fields)
        touch(con, line["book"])


def split(line_id, position):
    with db() as con:
        line = one(con, "SELECT * FROM lines WHERE id=?", line_id)
        left, right = line["text"][:position].rstrip(), line["text"][position:].lstrip()
        if line["locked"] or not left or not right or line["kind"] == "silence":
            raise ValueError("Place the cursor between two words on an unlocked line.")
        con.execute(
            "UPDATE lines SET idx=idx+1 WHERE chapter=? AND idx>?", (line["chapter"], line["idx"])
        )
        reset = dict(audio="", seconds=0, manual=1, issue="")
        change(con, "lines", line_id, dict(**reset, text=left, original=left, pause=150))
        line.update(**reset, id=uid(), idx=line["idx"] + 1, text=right, original=right, before=0)
        add(con, "lines", line)
        touch(con, one(con, "SELECT book FROM chapters WHERE id=?", line["chapter"])["book"])


class Word(BaseModel):
    word: str = Field(min_length=1, max_length=150)
    ipa: str = Field(default="", max_length=240)
    fallback: str = Field(default="", max_length=240)
    scope: Literal["global", "series", "book", "actor", "line"] = "book"
    actor: str = ""
    line: str = ""


def _uses_rule(lex, line, changed_ids):
    # Follow Lexicon.apply's longest-first choice for overlapping phrases.
    offset = 0
    for start, end, entry in sorted(lex.matches(line), key=lambda span: (span[0], -span[1])):
        if start < offset:
            continue
        if entry["id"] in changed_ids:
            return True
        offset = end
    return False


def affected(con, w, changed_ids=None):
    """Check the winning rules after a save or immediately before a deletion."""
    if changed_ids is None:
        changed_ids = {w["id"]}
    condition = "1"
    args = []
    if w["scope"] == "series":
        condition = "series=? COLLATE NOCASE"
        args = [w["owner"]]
    elif w["scope"] != "global":
        condition = "id=?"
        args = [w["owner"]]
    for book in rows(con, "SELECT id,series FROM books WHERE " + condition, *args):
        candidates = con.execute(
            """SELECT l.id,l.text,l.speaker FROM lines l JOIN chapters c ON c.id=l.chapter
            WHERE c.book=? AND l.locked=0 AND l.audio<>'' AND (?='' OR l.speaker=?) AND (?='' OR l.id=?)""",
            (book["id"], w["actor"], w["actor"], w["line"], w["line"]),
        )
        first = candidates.fetchone()
        if first is None:
            continue
        lex = Lexicon(dictionary(con, book))
        ids = [
            (line["id"],)
            for line in chain((first,), candidates)
            if _uses_rule(lex, dict(line), changed_ids)
        ]
        con.executemany("UPDATE lines SET audio='',seconds=0,issue='' WHERE id=?", ids)


def _word_item(con, book, w):
    item = w.model_dump()
    for key in ("word", "ipa", "fallback"):
        item[key] = item[key].strip()
    if not item["word"] or not (item["ipa"] or item["fallback"]):
        raise ValueError("Enter a word and a spoken spelling or IPA.")
    item["owner"] = book
    if w.scope == "series":
        item["owner"] = one(con, "SELECT series FROM books WHERE id=?", book)["series"]
        if not item["owner"]:
            raise ValueError("Set the book’s series first.")
    if w.scope == "global":
        item["owner"] = ""
    if w.scope == "actor":
        actor = one(con, "SELECT name FROM actors WHERE name=? AND book=?", w.actor, book)
        item["actor"] = actor["name"]
    else:
        item["actor"] = ""
    if w.scope == "line":
        one(
            con,
            "SELECT l.id FROM lines l JOIN chapters c ON c.id=l.chapter WHERE l.id=? AND c.book=?",
            w.line,
            book,
        )
    else:
        item["line"] = ""
    return item


def _save_group(con, items):
    # Load each target once. SQLite NOCASE only handles ASCII word spellings.
    target = next(iter(items.values()))
    owner = "owner=:owner COLLATE NOCASE" if target["scope"] == "series" else "owner=:owner"
    existing = defaultdict(list)
    for row in con.execute(
        f"SELECT * FROM words WHERE scope=:scope AND {owner} AND actor=:actor AND line=:line",
        target,
    ):
        key = _fold(row["word"])
        if key in items:
            existing[key].append(row)

    changed = set()
    for key, item in items.items():
        previous = existing.get(key, [])
        if len(previous) == 1 and all(previous[0][k] == item[k] for k in ("ipa", "fallback")):
            continue
        con.executemany("DELETE FROM words WHERE id=?", ((row["id"],) for row in previous))
        rule_id = uid()
        add(con, "words", dict(id=rule_id, **item))
        changed.add(rule_id)
    if changed:
        affected(con, target, changed)
    return bool(changed)


def bulk_words(con, book, entries):
    groups = defaultdict(dict)
    for w in entries:
        item = _word_item(con, book, w)
        target = (item["scope"], item["owner"], item["actor"], item["line"])
        groups[target][_fold(item["word"])] = item
    changed = False
    for items in groups.values():
        changed |= _save_group(con, items)
    if changed:
        touch(con, book)
    return changed


def save_word(con, book, w):
    return bulk_words(con, book, [w])


def vocabulary(book):
    with db() as con:
        data = one(con, "SELECT * FROM books WHERE id=?", book)
        known = {_fold(w["word"]) for w in dictionary(con, data)}
        candidates = Counter()
        for line in con.execute("SELECT source FROM chapters WHERE book=?", (book,)):
            candidates.update(
                re.findall(r"(?<![.!?\n])\s+([A-ZÀ-ÖØ-Þ][^\W\d_]{3,}(?:[-’'][^\W\d_]+)*)\b", line[0])
            )
        ignore = set(
            "the that these those then they there with this when where while because from some what every never after before chapter part book your about which could have would should here said another more than will into only".split()
        )
        return [
            dict(word=w, count=n)
            for w, n in candidates.most_common(250)
            if _fold(w) not in known | ignore
        ][:60]
