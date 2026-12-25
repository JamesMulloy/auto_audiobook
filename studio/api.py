"""Loopback desktop API. Each launch has a fresh capability shared with its own window."""

import asyncio
import csv
import io
import json
import logging
import os
import re
import secrets
import sys
import tempfile
import time
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError

from . import assistant, audio, editing, engines, notebook, openrouter_speech, providers, sharing
from .db import (
    MEDIA,
    ORIGINALS,
    ROOT,
    change,
    db,
    dictionary,
    export_folder,
    init,
    installed_local_voice,
    is_solo,
    library,
    local_voices,
    one,
    preferred_narrator,
    project,
    rows,
    select_lines,
    set_preference,
    touch,
)
from .work import cover_image, ingest, job, perform

TOKEN = secrets.token_urlsafe(32)
ASSISTANT_TOKEN = secrets.token_urlsafe(32)
UNATTENDED_TOKEN = secrets.token_urlsafe(32)
_writes = asyncio.Lock()
_during_job = {
    "/api/stop",
    "/api/open",
    "/api/discover",
    "/api/approval",
    "/api/chat-access/revoke",
    "/api/assistant/stop_job",
    *("/api/assistant/" + name for name in assistant.READ_ONLY),
}
WEB = Path(__file__).resolve().parents[1] / "ui" / "dist"
BOOK_EXTENSIONS = {".epub", ".txt", ".pdf", ".md", ".markdown", ".docx"}
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
init()


@app.middleware("http")
async def protect(request: Request, call_next):
    path = request.url.path
    if request.url.hostname not in ("127.0.0.1", "localhost", "testserver"):
        return JSONResponse({"detail": "Invalid host"}, 400)
    if path.startswith("/api/assistant/"):
        key = request.headers.get("x-assistant-key", "").encode()
        request.state.unattended = secrets.compare_digest(key, UNATTENDED_TOKEN.encode())
        if not request.state.unattended and not secrets.compare_digest(key, ASSISTANT_TOKEN.encode()):
            return JSONResponse({"detail": "Reconnect to Folio."}, 403)
        app.state.last_activity = time.monotonic()
    elif path.startswith(("/api/", "/media/")):
        key = request.headers.get("x-studio-key", "")
        if path.startswith("/media/"):
            key = request.query_params.get("k", "")
        if not secrets.compare_digest(key.encode(), TOKEN.encode()):
            return JSONResponse({"detail": "Open Folio again from the desktop."}, 403)
    if request.method == "GET" or path in _during_job:
        response = await call_next(request)
    else:
        # A window and one or more chat clients can now write at the same time.
        async with _writes:
            if job.active:
                return JSONResponse(
                    {"detail": "Finish or stop the current task before making changes."}, 409
                )
            response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; connect-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(ValueError)
async def bad_request(request, exc):
    return JSONResponse({"detail": str(exc)[:400]}, 400)


@app.exception_handler(RequestValidationError)
async def bad_data(request, exc):
    e = exc.errors()[0]
    return JSONResponse({"detail": f"{e['loc'][-1]} · {e['msg']}"}, 422)


@app.exception_handler(Exception)
async def problem(request, exc):
    logging.exception("Unable to complete request")
    return JSONResponse({"detail": "Couldn’t finish. Check the app log in the library folder."}, 500)


@app.get("/media/{name}")
def media(name: str):
    if not re.fullmatch("[a-f0-9]{16,64}\\.(jpg|wav)", name) or not (MEDIA / name).is_file():
        raise ValueError("Recording or cover not found.")
    return FileResponse(MEDIA / name)


@app.get("/api/status")
def status(id: str = ""):
    return job.status(id)


@app.post("/api/stop")
def stop(id: str = ""):
    return job.cancel(id)


class Decision(BaseModel):
    id: str
    allow: bool


@app.post("/api/approval")
def approve(data: Decision):
    job.approve(data.id, data.allow)
    return True


@app.get("/api/assistant/ready")
def ready():
    return "Folio"


@app.post("/api/assistant/{command}")
def control(command: str, data: dict, request: Request):
    if command not in assistant.COMMANDS:
        raise ValueError("Unknown Folio command.")
    client = sharing.connection.set(request.headers.get("x-folio-client", ""))
    mode = sharing.unattended.set(request.state.unattended)
    try:
        if sharing.unattended.get():
            sharing.current()
        elif show_window := getattr(app.state, "show_window", None):
            show_window()
        return assistant.COMMANDS[command](**data)
    except ValidationError as e:
        raise RequestValidationError(e.errors()) from None
    finally:
        sharing.unattended.reset(mode)
        sharing.connection.reset(client)


@app.get("/api/chat-access")
def chat_access():
    python = Path(sys.executable).with_name("python.exe")
    server = Path(__file__).resolve().parents[1] / "folio_mcp.py"
    return dict(grants=sharing.active(), command=str(python), args=[str(server)])


@app.post("/api/chat-access/revoke")
def revoke_access(book: str):
    sharing.revoke(book)
    return True


@app.get("/api/setup")
def setup():
    voices = audio.catalog()
    references = engines.reference_engines()
    designers = ["breeze"] if "breeze" in references else []
    if engines.qwen_ready("voicedesign"):
        designers.append("qwen")
    with db() as con:
        narrator = preferred_narrator(con, voices)
    return dict(
        connections=providers.get_connections(),
        preferred_narrator=narrator,
        voices=voices,
        design=bool(designers),
        design_engines=designers,
        clone=bool(references),
        reference_engines=references,
        audit=engines.audit_ready(),
        folder=str(ROOT),
        output=str(export_folder()),
        desktop=hasattr(app.state, "choose_folder"),
    )


class NarratorPreference(BaseModel):
    voice: str = Field(max_length=400)


@app.post("/api/preferred-narrator")
def save_preferred_narrator(data: NarratorPreference):
    with db() as con:
        if data.voice and not installed_local_voice(data.voice, local_voices(con)):
            raise ValueError("Choose an installed local narrator.")
        set_preference(con, "preferred_narrator", data.voice)
    return True


@app.post("/api/destination")
def destination():
    if not hasattr(app.state, "choose_folder"):
        raise ValueError("Choose an output folder in the desktop app.")
    selection = app.state.choose_folder(str(export_folder()))
    if selection:
        with db() as con:
            con.execute("INSERT OR REPLACE INTO preferences VALUES('output',?)", (selection[0],))
    return str(export_folder())


@app.get("/api/library")
def books(archived: bool = False):
    return library(archived)


def save_upload(file, folder, limit):
    target = folder / ("input" + Path(file.filename or "file").suffix.lower())
    with target.open("wb") as f:
        while chunk := file.file.read(1024 * 1024):
            if f.tell() + len(chunk) > limit * 1024 * 1024:
                raise ValueError(f"Please choose a file smaller than {limit} MB.")
            f.write(chunk)
    return target


@app.post("/api/import")
def upload(
    file: UploadFile | None = File(None),
    text: str = Form(""),
    title: str = Form(""),
    author: str = Form(""),
    series: str = Form(""),
    profile: str = Form("fiction"),
    demo: bool = Form(False),
    paragraphs: bool = Form(False),
):
    return import_source(
        file,
        text,
        title,
        author,
        series,
        profile,
        demo,
        paragraphs,
        lambda task: job.start("Import book", "", task),
    )


def import_source(file, text, title, author, series, profile, demo, paragraphs, submit):
    """Stage a private copy for ingest, which consumes its input even on failure."""
    folder = Path(tempfile.mkdtemp(dir=ROOT))
    try:
        if demo:
            path = folder / "The Lightkeeper’s Map.txt"
            path.write_bytes(Path(__file__).with_name("sample.txt").read_bytes())
            title = "The Lightkeeper’s Map"
            author = "Folio · Sample story"
        elif file:
            if Path(file.filename or "").suffix.lower() not in BOOK_EXTENSIONS:
                raise ValueError("Choose an EPUB, TXT, DOCX, PDF or Markdown file.")
            path = save_upload(file, folder, 300)
            stem = Path(file.filename).stem
            if not title and stem and path.suffix in (".txt", ".md", ".markdown"):
                title = stem[:300]
            # Pass a safe filename so PDF and EPUB fallback titles remain useful.
            safe = re.sub(r"[^\w .’()-]", "_", stem)[:90].strip(". ")
            if safe and not Path(safe).is_reserved():
                path = path.rename(folder / (safe + path.suffix))
        elif text.strip():
            path = folder / "Pasted text.txt"
            path.write_text(text, encoding="utf-8")
        else:
            raise ValueError("Select a file or paste some text.")
        illustration = WEB / "sample.png" if demo else None
        return submit(
            lambda j: ingest(
                path, title, author, series, profile, j, illustration, paragraphs=paragraphs
            ),
        )
    except Exception:
        if folder.exists():
            for item in folder.iterdir():
                item.unlink()
            folder.rmdir()
        raise


@app.get("/api/books/{book}")
def get_book(book: str):
    return project(book)


@app.put("/api/books/{book}")
def update_book(book: str, data: editing.BookDetails):
    editing.details(book, data)
    return True


@app.post("/api/books/{book}/archive")
def archive(book: str, archived: bool):
    with db() as con:
        change(con, "books", book, dict(archived=int(archived)))
    if archived:
        sharing.revoke(book)
    return True


class Note(BaseModel, extra="forbid"):
    title: str
    body: str
    actor: str = ""
    note_id: str = ""


@app.get("/api/books/{book}/notes")
def notes(book: str):
    return notebook.get_notes(book)


@app.post("/api/books/{book}/notes")
def save_note(book: str, data: Note):
    return notebook.save_note(book, **data.model_dump())


@app.delete("/api/books/{book}/notes/{note_id}")
def delete_note(book: str, note_id: str):
    notebook.delete_note(book, note_id)
    return True


@app.post("/api/books/{book}/cover")
def set_cover(book: str, file: UploadFile = File(...)):
    try:
        image = cover_image(file.file.read(25 * 1024 * 1024))
    except (OSError, ValueError):
        raise ValueError("Choose a valid JPG, PNG or WebP cover up to 25 MB.") from None
    with db() as con:
        change(con, "books", book, dict(cover=image))
        touch(con, book)
    return True


@app.get("/api/books/{book}/lines")
def lines(
    book: str,
    chapter: str = "",
    actor: str = "",
    q: str = "",
    flagged: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(80, ge=1, le=250),
):
    with db() as con:
        return select_lines(con, book, chapter, actor, q, flagged, offset, limit)


@app.get("/api/chapters/{chapter}")
def source(chapter: str):
    with db() as con:
        return one(con, "SELECT source,title FROM chapters WHERE id=?", chapter)


@app.get("/api/lines/{line}/context")
def context(line: str):
    with db() as con:
        return rows(
            con,
            """SELECT b.idx,b.text,b.speaker FROM lines a JOIN lines b
            ON b.chapter=a.chapter AND b.idx BETWEEN a.idx-2 AND a.idx+2
            WHERE a.id=? ORDER BY b.idx""",
            line,
        )


@app.put("/api/chapters/{chapter}")
def rename(chapter: str, title: str = Query(min_length=1, max_length=200)):
    with db() as con:
        change(con, "chapters", chapter, dict(title=title.strip()))
    return True


@app.put("/api/lines/{line}")
def save_line(line: str, data: editing.LineEdit):
    editing.edit(line, data)
    return True


@app.post("/api/lines/{line}/split")
def split(line: str, position: int):
    editing.split(line, position)
    return True


@app.post("/api/books/{book}/cast")
def save_actor(book: str, data: editing.Actor, actor: str = ""):
    editing.cast(book, actor, data)
    return True


class NarrationMode(BaseModel):
    solo: bool


@app.post("/api/books/{book}/solo")
def set_narration_mode(book: str, data: NarrationMode):
    editing.set_solo(book, data.solo)
    return True


@app.post("/api/books/{book}/merge")
def merge(book: str, actor: str, target: str):
    editing.merge(book, actor, target)
    return True


class Casting(BaseModel):
    voices: list[str] = Field(min_length=1)
    keep_narrator: bool = False


@app.post("/api/books/{book}/recast")
def recast(book: str, data: Casting):
    pool = {v["id"] for v in audio.catalog() if v["available"]}
    if not set(data.voices) <= pool:
        raise ValueError("Choose installed voices.")
    return editing.recast(book, data.voices, data.keep_narrator)


@app.get("/api/books/{book}/vocabulary")
def vocabulary(book: str):
    return editing.vocabulary(book)


@app.post("/api/books/{book}/words")
def words(book: str, data: editing.Word):
    with db() as con:
        editing.save_word(con, book, data)
    return True


@app.delete("/api/words/{word}")
def delete_word(word: str):
    with db() as con:
        item = one(con, "SELECT * FROM words WHERE id=?", word)
        editing.affected(con, item)
        con.execute("DELETE FROM words WHERE id=?", (word,))
    return True


@app.post("/api/books/{book}/dictionary")
def add_dictionary(book: str, file: UploadFile = File(...)):
    raw = file.file.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError("Use a dictionary file under 2 MB.")
    text = raw.decode("utf-8-sig")
    suffix = Path(file.filename).suffix.lower()
    if suffix == ".json":
        items = json.loads(text)
    elif suffix == ".csv":
        items = list(csv.DictReader(io.StringIO(text)))
    else:
        items = [
            dict(zip(["word", "ipa", "fallback"], s.split("\t"), strict=False))
            for s in text.splitlines()
            if s.strip()
        ]
    if not isinstance(items, list) or not 1 <= len(items) <= 5000:
        raise ValueError("Provide a list with 1 to 5,000 pronunciations.")
    with db() as con:
        entries = []
        for index, e in enumerate(items, 1):
            try:
                entries.append(
                    editing.Word(
                        word=e["word"], ipa=e.get("ipa") or "", fallback=e.get("fallback") or ""
                    )
                )
            except (ValueError, TypeError, KeyError):
                raise ValueError(
                    f"Check entry {index}. Include word and either ipa or fallback. No changes saved."
                ) from None
        editing.bulk_words(con, book, entries)
    return len(items)


@app.post("/api/connections")
def save_connection(data: providers.Connection):
    return providers.save(data)


@app.delete("/api/connections/{pid}")
def delete_connection(pid: str):
    providers.remove(pid)
    return True


@app.post("/api/discover")
def discover(data: providers.Connection):
    try:
        return providers.discover(data)
    except (KeyError, TypeError, json.JSONDecodeError):
        raise ValueError("Cannot list models. Enter a model ID manually.") from None


@app.get("/api/openrouter/speech-models")
def openrouter_models():
    return openrouter_speech.catalog()


@app.post("/api/voices")
def voice(name: str = Form(...), transcript: str = Form(""), file: UploadFile = File(...)):
    references = engines.reference_engines()
    if not references:
        raise ValueError("Install Breeze, Fish Audio or Qwen Base to use a recorded voice.")
    if not name.strip():
        raise ValueError("Enter a name for this voice.")
    if "qwen" not in references and not transcript.strip():
        raise ValueError("Breeze and Fish Audio need an exact transcript of the sample.")
    if "\x00" in transcript:
        raise ValueError("Enter a transcript without null characters.")
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        path = save_upload(file, Path(tmp), 50)
        return audio.add_voice(name.strip(), "Imported reference", transcript.strip(), path)


@app.get("/api/books/{book}/terms")
def terms(book: str, offset: int = Query(0, ge=0)):
    from . import term_finder

    return term_finder.find_terms(book, offset)


@app.get("/api/books/{book}/highlights")
def highlights(book: str):
    from .highlights import suggest_scenes

    return suggest_scenes(book)


@app.get("/api/books/{book}/checkup")
def checkup(book: str, chapter: str = ""):
    from .checkup import check_book

    return check_book(book, chapter)


@app.get("/api/books/{book}/locate/{line}")
def locate(book: str, line: str):
    with db() as con:
        return one(
            con,
            """SELECT l.chapter, (SELECT count(*) FROM lines b WHERE b.chapter=l.chapter
               AND (b.idx,b.rowid)<(l.idx,l.rowid)) AS offset
               FROM lines l JOIN chapters c ON c.id=l.chapter WHERE c.book=? AND l.id=?""",
            book,
            line,
        )


@app.get("/api/pins")
def pins():
    with db() as con:
        return [
            r["id"]
            for r in con.execute(
                """SELECT b.id FROM books b JOIN preferences p ON p.key='pin:'||b.id
               WHERE p.value='1' ORDER BY b.id"""
            )
        ]


class Pin(BaseModel):
    book: str
    pinned: bool


@app.post("/api/pins")
def pin(data: Pin):
    with db() as con:
        one(con, "SELECT id FROM books WHERE id=?", data.book)
        set_preference(con, "pin:" + data.book, "1" if data.pinned else "")
    return pins()


@app.get("/api/books/{book}/transfer")
def transfer_preview(book: str, source: str):
    from . import cast_transfer

    return cast_transfer.plan_transfer(book, source)


class Transfer(BaseModel):
    source: str
    actors: list[str] = Field(min_length=1)
    roles: list[dict] = Field(min_length=1)


@app.post("/api/books/{book}/transfer")
def transfer(book: str, data: Transfer):
    from . import cast_transfer

    return cast_transfer.apply_transfer(book, data.source, data.actors, preview=data.roles)


class Action(BaseModel):
    kind: Literal[
        "analyze", "preview", "scene", "record", "retake", "export", "design", "test", "audit"
    ]
    book: str = ""
    chapter: str = ""
    line: str = ""
    actor: str = ""
    limit: int = Field(default=0, ge=0, le=100)
    voice: str = ""
    rate: float | None = Field(default=None, ge=0.7, le=1.4)
    direction: str | None = None
    text: str = Field(default="", max_length=3000)
    name: str = ""
    description: str = ""
    design_engine: Literal["qwen", "breeze"] = "qwen"
    language: str = "English"
    seed: int = Field(default=42, ge=0, le=2147483647)
    word: str = ""
    ipa: str = ""
    fallback: str = ""
    formats: list[
        Literal["m4b", "mp3", "chapters", "wav", "flac", "html", "srt", "vtt", "csv", "json"]
    ] = []
    confirmed: list[str] = []
    check_speech: bool = False
    audition: bool = False
    flags: bool = False
    provider: str = ""


@app.post("/api/usage")
def usage(data: Action):
    return estimate_usage(data)


def estimate_usage(data: Action, check=None):
    """Estimate work locally before asking to send text. The worker checks consent again."""
    if data.kind == "preview":
        from .pronunciation import Lexicon

        if not data.voice.startswith("external:"):
            return dict(ids=[], lines=0, chars=0, byProvider={})
        if data.word:
            entries = [dict(word=data.word, ipa=data.ipa, fallback=data.fallback)]
        elif data.book:
            with db() as con:
                entries = dictionary(con, one(con, "SELECT id,series FROM books WHERE id=?", data.book))
        else:
            entries = []
        text, _ = Lexicon(entries).apply(dict(text=data.text, speaker=data.actor, id=data.line), False)
        pid = data.voice.split(":", 2)[1]
        amount = dict(chars=len(text), bytes=len(text.encode()))
        return dict(ids=[pid], lines=1, chars=len(text), byProvider={pid: amount})
    if data.kind == "scene":
        from . import scenes

        lines = scenes.select_scene(data.book, data.line, data.limit)
        return scene_usage(project(data.book), lines, check=check)
    with db() as con:
        if data.kind == "analyze":
            from .analysis import signature_for

            provider = providers.lookup(data.provider)
            sig = signature_for(provider)
            if provider.adapter == "ollama" and not provider.model:
                sig = "unresolved"
            result = one(
                con,
                """SELECT count(*) AS lines,coalesce(sum(length(l.text)),0) AS chars FROM lines l
              JOIN chapters c ON c.id=l.chapter WHERE c.book=? AND (?='' OR c.id=?) AND l.locked=0 AND l.manual=0
              AND l.kind NOT IN ('heading','silence') AND l.analyzed<>? AND (?=0 OR l.review<>'')""",
                data.book,
                data.chapter,
                data.chapter,
                sig,
                data.flags,
            )
            return dict(ids=[data.provider], **result)
        if data.kind == "export" and not set(data.formats) - {"csv", "json"}:
            return dict(ids=[], lines=0, chars=0, byProvider={})
        chapter = "" if data.line else data.chapter
        words = dictionary(con, one(con, "SELECT id,series FROM books WHERE id=?", data.book))
        selected = con.execute(
            """SELECT a.voice,l.audio,l.kind,l.locked,l.id,l.speaker,l.text FROM lines l
            JOIN chapters c ON c.id=l.chapter JOIN actors a ON a.book=c.book
            AND a.name=CASE WHEN ? THEN 'Narrator' ELSE l.speaker END
            WHERE c.book=? AND (?='' OR c.id=?) AND (?='' OR l.id=?) ORDER BY c.idx,l.idx LIMIT ?""",
            (
                is_solo(con, data.book),
                data.book,
                chapter,
                chapter,
                data.line,
                data.line,
                data.limit or -1,
            ),
        )
        return speech_usage(selected, words, retake=data.kind == "retake", check=check)


def scene_usage(info, lines, check=None):
    cast = {a["name"]: a["voice"] for a in info["actors"]}
    return speech_usage(
        (dict(line, voice=cast["Narrator" if info["solo"] else line["speaker"]]) for line in lines),
        info["words"],
        check=check,
    )


def speech_usage(selected, words, *, retake=False, check=None):
    from .pronunciation import Lexicon

    lexicon = Lexicon(words) if words else None
    by_provider = {}
    cached = {}
    pending = 0
    for line in selected:
        if check:
            check()
        if line["locked"] or line["kind"] == "silence" or not line["voice"].startswith("external:"):
            continue
        if not retake and (name := line["audio"]):
            if name not in cached:
                cached[name] = audio.take_duration(name) is not None
            if cached[name]:
                continue
        pid = line["voice"].split(":", 2)[1]
        totals = by_provider.setdefault(pid, {"chars": 0, "bytes": 0})
        text = lexicon.apply(dict(line), False)[0] if lexicon else line["text"]
        totals["chars"] += len(text)
        totals["bytes"] += len(text.encode())
        pending += 1
    return dict(
        ids=sorted(by_provider),
        lines=pending,
        chars=sum(totals["chars"] for totals in by_provider.values()),
        byProvider=by_provider,
    )


@app.post("/api/run")
def run(data: Action):
    names = dict(
        record="Record audio",
        retake="New take",
        preview="Voice preview",
        scene="Scene preview",
        export="Export",
        analyze="Identify speakers",
        test="Test connection",
        design="Design voice",
        audit="Check speech",
    )
    return job.start(names[data.kind], data.book, lambda j: perform(data, j))


@app.post("/api/open")
def open_folder(export: str = "", book: str = ""):
    path = ROOT
    if export:
        with db() as con:
            path = Path(one(con, "SELECT path FROM exports WHERE id=?", export)["path"])
    if book:
        if not re.fullmatch("[0-9a-f]{16}", book):
            raise ValueError("Invalid book.")
        path = ORIGINALS
    if not path.is_dir():
        raise ValueError("That folder has been moved or deleted.")
    os.startfile(path)
    return True


if WEB.exists():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="app")
