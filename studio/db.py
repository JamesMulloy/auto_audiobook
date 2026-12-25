"""The library index. Audio, originals, and exports stay outside the index."""

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(
    os.environ.get("AUTOBOOK_HOME")
    or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AutoAudiobook"
)
MEDIA = ROOT / "media"
ORIGINALS = ROOT / "originals"
EXPORTS = ROOT / "exports"
VOICES = [
    "mesmer:" + x for x in "edwin maeve hugh bryony trevor everly miles hadley wren heart".split()
]


def uid():
    return uuid.uuid4().hex[:16]


@contextmanager
def db():
    conn = sqlite3.connect(ROOT / "library.sqlite3", timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            yield conn
    finally:
        conn.close()


def rows(conn, query, *params):
    return [dict(row) for row in conn.execute(query, params)]


def one(conn, query, *params):
    item = conn.execute(query, params).fetchone()
    if not item:
        raise ValueError("That item is no longer in the library.")
    return dict(item)


def add(conn, table, data):
    conn.execute(
        f"INSERT INTO {table} ({','.join(data)}) VALUES ({','.join('?' for _ in data)})",
        list(data.values()),
    )


def change(conn, table, id, data):
    if data:
        conn.execute(
            f"UPDATE {table} SET {','.join(k + '=?' for k in data)} WHERE id=?", [*data.values(), id]
        )


def init():
    for folder in (ROOT, MEDIA, ORIGINALS, EXPORTS):
        folder.mkdir(exist_ok=True, parents=True)
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("""
        CREATE TABLE IF NOT EXISTS books(
          id TEXT PRIMARY KEY, title TEXT, author TEXT, series TEXT, profile TEXT,
          cover TEXT DEFAULT '', warnings TEXT, updated REAL, archived INTEGER DEFAULT 0, language TEXT DEFAULT 'English');
        CREATE INDEX IF NOT EXISTS books_by_archive ON books(archived,id);
        CREATE TABLE IF NOT EXISTS chapters(
          id TEXT PRIMARY KEY, book TEXT REFERENCES books ON DELETE CASCADE, idx INTEGER, title TEXT, source TEXT);
        CREATE INDEX IF NOT EXISTS chapter_book ON chapters(book,idx);
        CREATE TABLE IF NOT EXISTS actors(
          id TEXT PRIMARY KEY, book TEXT REFERENCES books ON DELETE CASCADE, name TEXT COLLATE NOCASE,
          voice TEXT, aliases TEXT DEFAULT '', direction TEXT DEFAULT '', rate REAL DEFAULT 1,
          UNIQUE(book,name));
        CREATE TABLE IF NOT EXISTS notes(
          id TEXT PRIMARY KEY, book TEXT NOT NULL REFERENCES books ON DELETE CASCADE,
          actor TEXT REFERENCES actors ON DELETE SET NULL, title TEXT NOT NULL,
          body TEXT NOT NULL, updated REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS notes_by_book ON notes(book,updated);
        CREATE INDEX IF NOT EXISTS notes_by_actor ON notes(actor);
        CREATE TABLE IF NOT EXISTS lines(
          id TEXT PRIMARY KEY, chapter TEXT REFERENCES chapters ON DELETE CASCADE, idx INTEGER, original TEXT, text TEXT,
          speaker TEXT COLLATE NOCASE, kind TEXT, scene INTEGER, emotion TEXT, delivery TEXT, confidence REAL, review TEXT,
          speed REAL DEFAULT 1, before INTEGER DEFAULT 0, pause INTEGER DEFAULT 200, locked INTEGER DEFAULT 0,
          manual INTEGER DEFAULT 0, take INTEGER DEFAULT 0, audio TEXT DEFAULT '', seconds REAL DEFAULT 0,
          issue TEXT DEFAULT '', analyzed TEXT DEFAULT '');
        CREATE INDEX IF NOT EXISTS line_order ON lines(chapter,idx);
        CREATE INDEX IF NOT EXISTS line_cast ON lines(chapter,speaker);
        CREATE TABLE IF NOT EXISTS words(
          id TEXT PRIMARY KEY, scope TEXT, owner TEXT, word TEXT, ipa TEXT, fallback TEXT, actor TEXT DEFAULT '', line TEXT DEFAULT '');
        CREATE INDEX IF NOT EXISTS word_lookup ON words(owner COLLATE NOCASE, word COLLATE NOCASE, scope);
        CREATE TABLE IF NOT EXISTS voices(
          id TEXT PRIMARY KEY, name TEXT, detail TEXT, transcript TEXT, audio TEXT);
        CREATE TABLE IF NOT EXISTS providers(id TEXT PRIMARY KEY, settings TEXT, secret TEXT);
        CREATE TABLE IF NOT EXISTS exports(id TEXT PRIMARY KEY, book TEXT, name TEXT, time REAL, path TEXT, files TEXT);
        CREATE TABLE IF NOT EXISTS audits(line TEXT REFERENCES lines ON DELETE CASCADE, audio TEXT, PRIMARY KEY(line,audio));
        CREATE INDEX IF NOT EXISTS audits_audio ON audits(audio);
        CREATE TABLE IF NOT EXISTS preferences(key TEXT PRIMARY KEY,value TEXT);
        """)
        if (
            not con.execute("SELECT 1 FROM providers").fetchone()
            and not (ROOT / "initialized").exists()
        ):
            for key, title, endpoint, model in (
                ("ollama", "Ollama", "http://127.0.0.1:11434", ""),
                ("codex", "ChatGPT · Codex CLI", "", ""),
                ("claude", "Claude Code", "", ""),
            ):
                add(
                    con,
                    "providers",
                    dict(
                        id=key,
                        settings=json.dumps(
                            dict(
                                id=key,
                                name=title,
                                kind="analysis",
                                adapter=key,
                                endpoint=endpoint,
                                model=model,
                            )
                        ),
                        secret="",
                    ),
                )
    (ROOT / "initialized").touch()


def export_folder():
    with db() as con:
        row = con.execute("SELECT value FROM preferences WHERE key='output'").fetchone()
    return Path(row[0]) if row else EXPORTS


def preference(con, key):
    row = con.execute("SELECT value FROM preferences WHERE key=?", (key,)).fetchone()
    return row[0] if row else ""


def set_preference(con, key, value):
    if value:
        con.execute("INSERT OR REPLACE INTO preferences VALUES(?,?)", (key, value))
    else:
        con.execute("DELETE FROM preferences WHERE key=?", (key,))


def is_solo(con, book):
    return preference(con, "solo:" + book) == "1"


def local_voices(con):
    from . import engines

    items = engines.catalog()
    references = engines.reference_engines()
    for v in rows(con, "SELECT * FROM voices ORDER BY rowid DESC"):
        recorded = (MEDIA / v["audio"]).is_file()
        items.append(dict(**v, engine="library", available="qwen" in references and recorded))
        if recorded and (v["transcript"] or "").strip():
            for engine in references:
                if engine != "qwen":
                    items.append(dict(v, id=f"{engine}:{v['id']}", engine=engine, available=True))
    return items


def installed_local_voice(voice, voices):
    return not voice.startswith("external:") and any(
        v["id"] == voice and v["available"] for v in voices
    )


def preferred_narrator(con, voices=None):
    voice = preference(con, "preferred_narrator")
    if not voice:
        return ""
    if voices is None:
        voices = local_voices(con)
    return voice if installed_local_voice(voice, voices) else ""


def touch(conn, book):
    change(conn, "books", book, dict(updated=time.time()))


def actor_for(conn, book, name):
    name = name.strip() or "Unknown"
    match = conn.execute("SELECT name FROM actors WHERE book=? AND name=?", (book, name)).fetchone()
    if match:
        return match[0]
    found = rows(conn, "SELECT * FROM actors WHERE book=? ORDER BY rowid", book)
    for a in found:
        if name.casefold() in [n.strip().casefold() for n in [a["name"], *a["aliases"].split(",")]]:
            return a["name"]
    voice = VOICES[0]
    direction = aliases = ""
    rate = 1
    if name not in ("Unknown", "Narrator"):
        used = {a["voice"] for a in found}
        voice = next((v for v in VOICES if v not in used), VOICES[1 + len(found) % (len(VOICES) - 1)])
    series = one(conn, "SELECT series FROM books WHERE id=?", book)["series"]
    prior = None
    if series and name != "Unknown":
        prior = conn.execute(
            """SELECT a.* FROM actors a JOIN books b ON b.id=a.book
          WHERE b.series=? COLLATE NOCASE AND b.id<>? AND a.name=? ORDER BY b.updated DESC LIMIT 1""",
            (series, book, name),
        ).fetchone()
    if prior:
        voice, direction, aliases, rate = (prior[k] for k in ("voice", "direction", "aliases", "rate"))
    elif name == "Narrator":
        voice = preferred_narrator(conn) or voice
    add(
        conn,
        "actors",
        dict(
            id=uid(), book=book, name=name, voice=voice, direction=direction, aliases=aliases, rate=rate
        ),
    )
    return name


def save_book(raw, title="", author="", series="", profile="fiction", book=None, cover=""):
    book = book or uid()
    with db() as con:
        add(
            con,
            "books",
            dict(
                id=book,
                title=title.strip() or raw.get("title") or "Untitled book",
                author=author.strip() or raw.get("author") or "",
                series=series.strip(),
                profile=profile,
                warnings=json.dumps(raw.get("warnings", [])),
                updated=time.time(),
                cover=cover,
            ),
        )
        speakers = {"Narrator": actor_for(con, book, "Narrator")}
        count = 0
        for i, c in enumerate(raw["chapters"], 1):
            if not c["segments"]:
                continue
            cid = uid()
            add(
                con,
                "chapters",
                dict(id=cid, book=book, idx=i, title=c["title"] or f"Chapter {i}", source=c["source"]),
            )
            data = []
            for j, s in enumerate(c["segments"], 1):
                name = s.get("speaker") or "Unknown"
                if name not in speakers:
                    speakers[name] = actor_for(con, book, name)
                data.append(
                    (
                        uid(),
                        cid,
                        j,
                        s["text"],
                        s["text"],
                        speakers[name],
                        s.get("kind", "narration"),
                        s.get("scene", 1),
                        s.get("emotion", "neutral"),
                        s.get("delivery", "natural"),
                        s.get("confidence", 1),
                        s.get("review") or "",
                        s.get("pause", 200),
                    )
                )
            con.executemany(
                "INSERT INTO lines(id,chapter,idx,original,text,speaker,kind,scene,emotion,delivery,confidence,review,pause) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                data,
            )
            count += len(data)
        if not count:
            raise ValueError("No readable text found. Try a different file or paste the text.")
    return book


STATS = """count(l.id) AS total, coalesce(sum(l.audio<>'' OR l.kind='silence'),0) AS ready,
    coalesce(sum(l.review<>'' OR l.issue<>''),0) AS flagged, coalesce(sum(length(l.text)),0) AS chars,
    coalesce(sum(CASE WHEN l.audio='' AND l.kind<>'silence' THEN length(l.text) ELSE 0 END),0) AS pending_chars,
    coalesce(sum(l.seconds+(l.pause+l.before)/1000.0),0) AS seconds"""


def library(archived=False):
    with db() as con:
        books = rows(
            con,
            f"""SELECT b.*,p.value AS solo,count(distinct c.id) AS chapters,{STATS} FROM books b
          LEFT JOIN preferences p ON p.key='solo:'||b.id
          JOIN chapters c ON c.book=b.id JOIN lines l ON l.chapter=c.id WHERE b.archived=?
          GROUP BY b.id ORDER BY b.updated DESC""",
            int(archived),
        )
        for book in books:
            book["solo"] = book["solo"] == "1"
        return books


def project(book):
    with db() as con:
        data = one(con, "SELECT * FROM books WHERE id=?", book)
        data["solo"] = is_solo(con, book)
        data["warnings"] = json.loads(data["warnings"])
        data["chapters"] = rows(
            con,
            f"""SELECT c.id,c.idx,c.title,{STATS} FROM chapters c JOIN lines l ON l.chapter=c.id
          WHERE c.book=? GROUP BY c.idx,c.rowid ORDER BY c.idx,c.rowid""",
            book,
        )
        data["actors"] = rows(
            con,
            """WITH counts AS (SELECT l.speaker,count(*) AS n FROM lines l JOIN chapters c ON c.id=l.chapter
        WHERE c.book=? GROUP BY l.speaker) SELECT a.*,coalesce(counts.n,0) AS n FROM actors a LEFT JOIN counts ON counts.speaker=a.name
        WHERE a.book=? ORDER BY a.name='Narrator' DESC, n DESC, a.name""",
            book,
            book,
        )
        data["words"] = dictionary(con, data)
        data["exports"] = rows(
            con, "SELECT * FROM exports WHERE book=? ORDER BY time DESC LIMIT 12", book
        )
        return data


def dictionary(con, book):
    return rows(
        con,
        """SELECT * FROM words WHERE scope='global' OR (scope='series' AND owner=? COLLATE NOCASE)
        OR (scope NOT IN ('series','global') AND owner=?) ORDER BY
        CASE scope WHEN 'line' THEN 1 WHEN 'actor' THEN 2 WHEN 'book' THEN 3 WHEN 'series' THEN 4 ELSE 5 END,length(word) DESC""",
        book["series"],
        book["id"],
    )


def select_lines(
    con, book, chapter="", actor="", query="", flagged=False, offset=0, limit=80, pending=False
):
    sql = """ FROM lines l JOIN chapters c ON c.id=l.chapter WHERE c.book=?"""
    args = [book]
    for predicate, value in (
        ("c.id=?", chapter),
        ("l.speaker=?", actor),
        ("instr(lower(l.text),lower(?))>0", query),
    ):
        if value:
            sql += " AND " + predicate
            args.append(value)
    if flagged:
        sql += " AND (l.review<>'' OR l.issue<>'')"
    if pending:
        sql += " AND l.kind<>'silence' AND l.audio=''"
    total = con.execute("SELECT count(*)" + sql, args).fetchone()[0]
    if offset >= total:
        return dict(total=total, items=[])
    items = rows(
        con,
        "SELECT l.*,c.idx AS number,c.title AS title" + sql + " ORDER BY c.idx,l.idx LIMIT ? OFFSET ?",
        *args,
        limit,
        offset,
    )
    return dict(total=total, items=items)


def invalidate(con, book, where="1", *args):
    con.execute(
        f"""UPDATE lines SET audio='',seconds=0,issue='' WHERE locked=0 AND chapter IN
      (SELECT id FROM chapters WHERE book=?) AND ({where})""",
        (book, *args),
    )
