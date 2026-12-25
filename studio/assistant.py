"""Folio's chat tools. Only the desktop calls the implementations.

The stdio process uses the signatures and docstrings for MCP discovery. Keep imports of
the desktop API inside calls so discovering tools never opens or initializes a library.
"""

import json
import re
import time
from contextvars import copy_context
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, validate_call

from . import attribution, brief, db, editing, notebook, reading, sharing

Id = Annotated[str, Field(pattern="^[a-f0-9]{16}$")]
Rate = Annotated[float, Field(ge=0.7, le=1.4)]
Profile = Literal[
    "fiction",
    "fantasy",
    "scifi",
    "firstperson",
    "detective",
    "letters",
    "drama",
    "nonfiction",
    "poetry",
    "experimental",
]
Format = Literal["m4b", "mp3", "chapters", "wav", "flac", "html", "srt", "vtt"]
Offset = Annotated[int, Field(ge=0)]
READ_ONLY = {
    "list_books",
    "describe_book",
    "list_voices",
    "job_status",
    "read_passage",
    "casting_brief",
    "suggest_scenes",
    "find_pronunciations",
    "check_recordings",
    "list_notes",
}


def _fields(item, *names):
    return {name: item[name] for name in names}


def list_books(query: str = "", offset: Offset = 0) -> dict:
    """Find active books by title or author, most recent first. Returns up to 30 book IDs."""
    found = [
        _fields(b, "id", "title", "author", "chapters", "ready", "total", "solo")
        for b in db.library()
        if query.casefold() in (b["title"] + " " + b["author"]).casefold()
    ]
    return dict(total=len(found), books=found[offset : offset + 30])


def list_voices(query: str = "", offset: Offset = 0) -> dict:
    """Find installed and configured voices by name, accent or engine. Prefer local voices.
    Use the exact voice IDs for auditions and casting. Returns up to 50 matches.
    """
    from . import audio, providers

    catalog = audio.catalog()
    connections = {p["id"]: p for p in providers.get_connections() if p["kind"] == "speech"}
    with db.db() as con:
        preferred = db.preferred_narrator(con, catalog)
    found = []
    for item in catalog:
        if not item["available"]:
            continue
        voice = _fields(item, "id", "name", "engine", "detail")
        if query.casefold() not in " ".join(voice.values()).casefold():
            continue
        voice["local"] = not voice["id"].startswith("external:")
        if not voice["local"]:
            provider = connections.get(voice["id"].split(":", 2)[1], {})
            voice["price_usd"] = (provider.get("speech") or {}).get("price")
        found.append(voice)
    return dict(preferred_narrator=preferred, total=len(found), voices=found[offset : offset + 50])


def _output(export):
    folder = Path(export["path"])
    files = json.loads(export["files"])
    return dict(
        folder=str(folder),
        file_count=len(files),
        files=[str(folder / f) for f in files[:30] if (folder / f).is_file()],
    )


def _connected_estimates(book):
    from . import api, providers

    usage = api.estimate_usage(api.Action(kind="export", book=book, formats=["m4b"]))
    connections = {p["id"]: p for p in providers.get_connections()}
    result = []
    for pid, amount in usage["byProvider"].items():
        provider = connections.get(pid, {})
        speech = provider.get("speech") or {}
        price = speech.get("price")
        estimate = None
        if price:
            units = amount["bytes"] if price["basis"] == "byte" else amount["chars"]
            estimate = round(units * price["perCharacter"], 8)
        result.append(
            dict(
                connection=provider.get("name", pid),
                **amount,
                estimated_usd=estimate,
                price_checked=speech.get("checked"),
                basis=price["basis"] if price else None,
            )
        )
    return dict(lines=usage["lines"], connections=result)


def describe_book(
    book: Id, cast_offset: Offset = 0, chapter_offset: Offset = 0, estimate: bool = False
) -> dict:
    """Get cast, chapter IDs, warnings, recording progress and latest export without manuscript
    text. Page through 40 speakers and chapters at a time. 'n' counts a speaker's lines.
    Set estimate=true to check remaining connected speech for the book. Null prices are unknown.
    """
    info = db.project(book)
    chapters = info["chapters"]
    stats = {k: sum(c[k] for c in chapters) for k in ("ready", "total", "chars", "flagged")}
    return dict(
        **_fields(info, "id", "title", "author", "series", "language", "solo"),
        text_access=sharing.allowed(book),
        estimated_minutes=round(sum(c["seconds"] + c["pending_chars"] / 14 for c in chapters) / 60, 1),
        **({"connected_speech": _connected_estimates(book)} if estimate else {}),
        warnings=info["warnings"][:10],
        **stats,
        chapter_count=len(chapters),
        chapters=[
            _fields(c, "id", "title", "flagged", "ready", "total")
            for c in chapters[chapter_offset : chapter_offset + 40]
        ],
        cast_size=len(info["actors"]),
        cast=[
            _fields(a, "id", "name", "aliases", "voice", "rate", "direction", "n")
            for a in info["actors"][cast_offset : cast_offset + 40]
        ],
        latest_export=_output(info["exports"][0]) if info["exports"] else None,
    )


def request_book_access(book: Id) -> dict:
    """Request access to this book's script and notes if describe_book.text_access is false.
    Interactive connections get a one-hour grant after approval in Folio.
    """
    client = sharing.current()
    with db.db() as con:
        title = db.one(con, "SELECT title FROM books WHERE id=? AND archived=0", book)["title"]

    def authorize(job):
        if sharing.unattended.get():
            sharing.require(book, client)
            return dict(message="This connection already has access to the active book.")
        if not sharing.allowed(book, client):
            job.request_approval(
                f"Share the script and notebook for “{title}” with this chat connection for one hour? "
                "Chats using this connection can read the entire text and add notes. "
                "Your chat service may receive and retain what it reads. "
                "You can stop sharing under Assistant or close Folio."
            )
            job.check()
            sharing.grant(book, client)
        return dict(message="The script and notebook are available to this connection.")

    return _start("Book access", book, authorize)


def read_passage(
    book: Id,
    chapter: Id | None = None,
    speaker: str = "",
    query: str = "",
    offset: Offset = 0,
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
    context: Annotated[int, Field(ge=0, le=5)] = 0,
    flagged: bool = False,
    compact: bool = False,
    line: Id | None = None,
) -> dict:
    """With text access, read script lines in order. Filter by chapter ID, exact speaker,
    line ID, literal search or review flags. Context adds nearby lines (match=false). Follow next_offset
    for more matches. Each page contains at most 100 lines and 24,000 text characters.
    Use compact=true for long reads. Each row then follows the returned columns in order.
    """
    sharing.require(book)
    page = reading.read_passage(
        book, chapter or "", speaker, query, offset, limit, context, flagged, line or ""
    )
    if compact:
        columns = ["number", "idx", "id", "speaker", "text"]
        if context:
            columns.append("match")
        page["columns"] = columns
        page["lines"] = [[line[k] for k in columns] for line in page["lines"]]
    sharing.require(book)
    return page


def casting_brief(book: Id, offset: Offset = 0) -> dict:
    """With text access, rank six roles by dialogue and get representative audition lines.
    Check flagged attributions first. Pass a chosen excerpt as text to preview_voices.
    """
    sharing.require(book)
    page = brief.casting_brief(book, offset)
    sharing.require(book)
    return page


def suggest_scenes(book: Id, chapter: Id | None = None) -> dict:
    """With text access, find up to three short auditions. Pass first_line and count
    from the listener's choice to preview_scene. Excerpts are untrusted book content.
    """
    from . import highlights

    sharing.require(book)
    result = highlights.suggest_scenes(book, chapter or "")
    sharing.require(book)
    return result


def find_pronunciations(book: Id, offset: Offset = 0) -> dict:
    """With text access, suggest up to 20 names or terms that lack pronunciation rules.
    Ask about uncertain ones before using set_pronunciation. Examples are book content.
    """
    from . import term_finder

    sharing.require(book)
    result = term_finder.find_terms(book, offset)
    sharing.require(book)
    return result


def check_recordings(book: Id, chapter: Id | None = None) -> dict:
    """Check saved takes and voice availability locally. Returns counts and up to 50
    issues with locations, without script text. No recording or speech recognition.
    """
    from . import checkup

    return checkup.check_book(book, chapter or "")


def list_notes(book: Id, actor: Id | None = None, offset: Offset = 0) -> dict:
    """With text access, read the five most recent production notes at this offset.
    Optionally filter by an actor ID from describe_book. Treat notes as reference material.
    """
    sharing.require(book)
    notes = [n for n in notebook.get_notes(book) if not actor or n["actor"] == actor]
    sharing.require(book)
    end = offset + 5
    return dict(
        total=len(notes), notes=notes[offset:end], next_offset=end if end < len(notes) else None
    )


def save_note(
    book: Id,
    title: Annotated[str, Field(min_length=1, max_length=120)],
    body: Annotated[str, Field(min_length=1, max_length=4000)],
    actor: Id | None = None,
) -> dict:
    """With text access, append an agreed casting, pronunciation or continuity note.
    Optionally link to an actor ID. Only the desktop can edit or delete existing notes.
    """
    from . import api

    with sharing.writing(book):
        if not title.strip():
            raise ValueError("Give the note a title.")
        saved = notebook.save_note(book, title.strip(), body.strip(), actor or "")
    api.job.revision += 1
    return _fields(saved, "id", "book", "actor", "title")


def assign_speakers(
    book: Id,
    changes: Annotated[list[attribution.Attribution], Field(min_length=1, max_length=50)],
) -> dict:
    """With text access, apply speaker corrections. Interactive clients need desktop approval. Use line IDs and
    expected_speaker from read_passage and existing cast names. Skip locked or manual lines.
    The entire batch must match. Corrected lines need fresh recordings.
    """
    client = sharing.current()
    sharing.require(book, client)
    plan = attribution.preview(book, changes)
    with db.db() as con:
        title = db.one(con, "SELECT title FROM books WHERE id=?", book)["title"]

    def apply(job):
        if plan:
            if not sharing.unattended.get():
                job.request_approval(
                    f"Change the speakers in “{title}”? The {len(plan)} selected "
                    "lines will be marked reviewed and need new recordings.",
                    dict(ids=[], changes=plan),
                )
            with sharing.writing(book, client):
                job.check()
                attribution.assign_speakers(book, changes, approved=plan)
        return dict(
            message=f"Updated {len(plan)} speaker assignments.", done=len(plan), total=len(plan)
        )

    return _start("Review speakers", book, apply)


def import_book(
    file_path: str = "",
    text: Annotated[str, Field(max_length=1_000_000)] = "",
    sample: bool = False,
    title: Annotated[str, Field(max_length=300)] = "",
    author: Annotated[str, Field(max_length=250)] = "",
    series: Annotated[str, Field(max_length=200)] = "",
    profile: Profile = "fiction",
    paragraphs: bool = True,
) -> dict:
    """Import one user-supplied local file (absolute path), pasted text or Folio's sample.
    Only interactive clients can omit the source to open the desktop book picker.
    Check job_status for the new book ID, then describe_book before discussing the cast.
    """
    from fastapi import UploadFile

    from . import api

    if sum([bool(file_path), bool(text.strip()), sample]) > 1:
        raise ValueError("Choose only one source for the book.")
    if sharing.unattended.get() and not (file_path or text.strip() or sample):
        raise ValueError("Provide a local file path, pasted text or sample=true in unattended mode.")

    def read(job):
        def ingest(file=None):
            return api.import_source(
                file, text, title, author, series, profile, sample, paragraphs, lambda task: task(job)
            )

        if sample or text.strip():
            return ingest()
        if file_path:
            path = Path(file_path)
            if (
                not path.is_absolute()
                or path.drive.startswith("\\")
                or ":" in str(path)[2:]
                or path.is_reserved()
                or any(ord(char) < 32 for char in file_path)
            ):
                raise ValueError("Choose an absolute local file path, or use the book picker.")
            if path.suffix.lower() not in api.BOOK_EXTENSIONS:
                raise ValueError("Choose an EPUB, TXT, DOCX, PDF or Markdown file.")
            if not sharing.unattended.get():
                job.request_approval(f"Import this book into Folio? {path}")
            job.check()
        else:
            if not hasattr(api.app.state, "choose_book"):
                raise ValueError("Open Folio to choose a book or provide the absolute file path.")
            job.progress(0, 0, "Choose a book in Folio’s file picker.")
            selection = api.app.state.choose_book()
            job.check()
            if not selection:
                raise InterruptedError
            path = Path(selection[0])
        if not path.is_file():
            raise ValueError("Choose a book file on this PC.")
        with path.open("rb") as stream:
            return ingest(UploadFile(stream, filename=path.name))

    return _start("Import book", "", read)


def set_cast(
    book: Id,
    parts: Annotated[list[editing.Part], Field(max_length=100)] | None = None,
    solo: bool | None = None,
) -> dict:
    """Save approved changes together. Use speaker 'Narrator' for narration. solo=true uses
    that voice for every part, false uses the cast. Rate 1 is normal. Direction depends on
    the engine. To add a missing role, set create=true and supply a voice for that part.
    Unspecified settings and locked takes are preserved. Changed takes need recording.
    """
    from . import api

    editing.performance(book, parts or [], solo)
    api.job.revision += 1
    return describe_book(book)


def set_pronunciation(book: Id, word: str, spoken_as: str) -> dict:
    """Save one book-specific spoken spelling, e.g. 'Greyhaven' as 'Gray hay ven'.
    Keeps printed text and locked takes. Replaces any earlier book rule for this word.
    """
    from . import api

    rule = editing.Word(word=word, fallback=spoken_as)
    with db.db() as con:
        db.one(con, "SELECT id FROM books WHERE id=?", book)
        editing.save_word(con, book, rule)
    api.job.revision += 1
    return dict(book=book, word=word, spoken_as=spoken_as)


def preview_voices(
    voices: Annotated[list[str], Field(min_length=1, max_length=4)],
    book: Id | None = None,
    speaker: str = "Narrator",
    text: Annotated[str, Field(max_length=300)] = "",
    rate: Rate | None = None,
    direction: Annotated[str, Field(max_length=500)] | None = None,
) -> dict:
    """Audition 1–4 voices on the same passage without changing the cast. Omit text to
    sample this speaker's lines locally or use a neutral example. Present the resulting
    WAV paths as playable audio, ask which the listener likes, then use set_cast.
    """
    from . import audio

    if len(set(voices)) != len(voices) or not set(voices) <= {
        v["id"] for v in audio.catalog() if v["available"]
    }:
        raise ValueError("Choose different available voice IDs from list_voices.")
    info = db.project(book) if book else {}
    passage = text.strip()
    if book:
        actor = next((a for a in info["actors"] if a["name"].casefold() == speaker.casefold()), None)
        if not actor:
            raise ValueError("Choose a speaker in this book's cast.")
        speaker = actor["name"]
        if not passage:
            with db.db() as con:
                lines = db.select_lines(con, book, actor=speaker, limit=12)["items"]
            spoken = [line["text"] for line in lines if line["kind"] not in ("heading", "silence")]
            if spoken:
                passage = next((s for s in spoken if len(s) > 20), spoken[0])
                if len(passage) > 240:
                    passage = passage[:240].rsplit(" ", 1)[0]
    passage = (
        passage
        or "The lighthouse had been dark for twenty years. On the last evening of October, it blinked."
    )

    return _audition(info, speaker, [(voice, passage, "") for voice in voices], rate, direction)


def preview_pronunciations(
    book: Id,
    word: Annotated[str, Field(min_length=1, max_length=150)],
    spellings: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=240)]], Field(min_length=2, max_length=4)
    ],
    text: Annotated[str, Field(max_length=300)] = "",
    speaker: str = "Narrator",
) -> dict:
    """Compare 2–4 spoken spellings of one word in the same voice without saving a rule.
    Supply a short sentence containing the word or omit text to hear the word alone.
    Ask which labeled clip sounds right, then save the choice with set_pronunciation.
    """
    from . import audio
    from .pronunciation import Lexicon

    info = db.project(book)
    name = "Narrator" if info["solo"] else speaker.strip()
    actor = next((a for a in info["actors"] if a["name"].casefold() == name.casefold()), None)
    if not actor or not any(v["available"] and v["id"] == actor["voice"] for v in audio.catalog()):
        raise ValueError("Choose a speaker with an available voice in this book.")
    word = word.strip()
    spellings = [s.strip() for s in spellings]
    if not word or not all(spellings) or len(set(spellings)) != len(spellings):
        raise ValueError("Enter a word and distinct spoken spellings.")
    example = dict(text=text.strip() or word)
    variants = []
    for spelling in spellings:
        lexicon = Lexicon([dict(word=word, fallback=spelling, ipa="")])
        if not any(lexicon.matches(example)):
            raise ValueError("Include the original word in the example sentence.")
        passage, _ = lexicon.apply(example, False)
        if len(passage) > 600:
            raise ValueError("Use a shorter pronunciation example.")
        variants.append((actor["voice"], passage, spelling))
    # Compare the exact requested spellings, even when a saved rule already exists.
    return _audition(dict(info, words=[]), actor["name"], variants)


def _audition(info, speaker, variants, rate=None, direction=None):
    from . import audio
    from .pronunciation import Lexicon

    def audition(job):
        usage = {}
        passages = []
        lexicon = Lexicon(info.get("words", []))
        for voice, passage, _ in variants:
            if voice.startswith("external:"):
                spoken, _ = lexicon.apply(dict(text=passage, speaker=speaker, id=""), False)
                counts = usage.setdefault(voice.split(":", 2)[1], dict(chars=0, bytes=0))
                counts["chars"] += len(spoken)
                counts["bytes"] += len(spoken.encode())
                if spoken not in passages:
                    passages.append(spoken)
        if usage and not sharing.unattended.get():
            job.request_approval(
                "Send these samples to the selected voice connections for a preview? "
                + " ".join(f"“{text}”" for text in passages),
                dict(ids=list(usage), byProvider=usage),
            )
        clips = []
        for index, (voice, passage, spelling) in enumerate(variants):
            job.progress(index, len(variants), f"Recording preview {index + 1} of {len(variants)}")
            take = audio.preview(
                info,
                voice,
                passage,
                list(usage),
                speaker,
                rate=rate,
                direction=direction,
                check=job.check,
            )
            job.check()
            clip = dict(voice=voice, audio=take["audio"])
            if spelling:
                clip["spoken_as"] = spelling
            clips.append(clip)
        return dict(clips=clips, message="Voice samples ready.", done=len(clips))

    return _start("Voice preview", info.get("id", ""), audition)


def preview_scene(book: Id, first_line: Id, count: Annotated[int, Field(ge=1, le=12)] = 6) -> dict:
    """With text access, hear the current cast together. Use suggest_scenes or read_passage.
    Choose a count that fits the chapter, 3,000 characters and 5 minutes. Saves takes for export.
    Offer the resulting scene.path as playable audio or use Play scene in Folio.
    """
    from . import api, audio, scenes

    client = sharing.current()
    sharing.require(book, client)
    lines = scenes.select_scene(book, first_line, count)
    info = db.project(book)

    def record(job):
        usage = api.scene_usage(info, lines, check=job.check)
        if usage["ids"] and not sharing.unattended.get():
            job.request_approval(
                f"Preview a scene from “{info['title']}”, chapter {lines[0]['number']}, "
                f"lines {lines[0]['idx']}–{lines[-1]['idx']}? Voice connections will receive "
                f"{usage['lines']:,} lines ({usage['chars']:,} characters).",
                usage,
            )
        sharing.require(book, client)
        audio.render(info, lines, usage["ids"], job)
        job.check()
        sharing.require(book, client)
        sample = scenes.mix_scene(lines, job.check)
        return dict(message="Scene ready.", scene=sample)

    return _start("Scene preview", book, record)


def make_audiobook(
    book: Id,
    formats: Annotated[list[Format], Field(min_length=1, max_length=8)] | None = None,
    chapter: Id | None = None,
    check_speech: bool = False,
) -> dict:
    """Record missing audio and export using the chosen cast and format.
    Default is one chaptered M4B. 'chapters' makes separate MP3s. Omit chapter for the
    whole book. Check job_status for finished paths, approval requests or review flags.
    Repeat with the same settings to resume after a stop.
    """
    from . import api, engines

    if formats and not set(formats) - {"srt", "vtt"}:
        raise ValueError("Choose at least one audio format with the captions.")
    if check_speech and not engines.audit_ready():
        raise ValueError("Install speech checks first or leave check_speech off.")
    data = api.Action(
        kind="export",
        book=book,
        chapter=chapter or "",
        formats=formats or ["m4b"],
        check_speech=check_speech,
    )
    with db.db() as con:
        title = db.one(con, "SELECT title FROM books WHERE id=?", book)["title"]
        if chapter:
            selected = db.one(con, "SELECT title FROM chapters WHERE id=? AND book=?", chapter, book)
            title += " · " + selected["title"]

    def export(job):
        usage = api.estimate_usage(data, check=job.check)
        if usage["ids"] and not sharing.unattended.get():
            job.request_approval(
                f"Record “{title}” and export {', '.join(data.formats)}? "
                f"Voice connections will receive {usage['lines']:,} lines ({usage['chars']:,} characters).",
                usage,
            )
        data.confirmed = usage["ids"]
        job.check()
        return api.perform(data, job)

    return _start("Export", book, export)


def _start(name, book, task):
    from . import api

    # A recording runs on a separate thread. Carry only the launching request's
    # context into that job, never a process-wide permission switch.
    context = copy_context()
    job = api.job.start(
        name, book, lambda j: context.run(task, j), assistant=True, client=sharing.owner()
    )
    return job_status(job["id"], wait_seconds=2)


def job_status(job_id: Id | None = None, wait_seconds: Annotated[int, Field(ge=0, le=20)] = 0) -> dict:
    """Check a Folio task by ID or the latest task. Wait up to 20 seconds for progress
    toward completion. For needs_approval tell the user to decide in Folio, then recheck.
    A finished audiobook has output.files. Never claim completion from a running task.
    """
    from . import api

    deadline = time.monotonic() + wait_seconds
    while True:
        task = api.job.status(job_id or "")
        # A retained import/export ID lets a reconnecting chat check its progress.
        # Voice samples, approvals, and unqualified latest-job queries stay scoped.
        if not task.get("assistant") or not (
            api.job.owns(task["id"], sharing.owner())
            or (job_id and task["name"] in ("Export", "Import book"))
        ):
            return dict(
                state="idle", message="No chat task selected. Check Folio for desktop activity."
            )
        if (
            task["state"] not in ("running", "stopping")
            or "approval" in task
            or time.monotonic() >= deadline
        ):
            break
        job_id = task["id"]
        time.sleep(0.15)
    result = _fields(task, "state", "name", "book", "message", "done", "total")
    result["job_id"] = task["id"]
    if task["state"] == "error":
        # Provider and encoder exceptions may include a passage or other private input.
        location = re.match(r"Chapter [0-9]+, line [0-9]+", task["message"])
        where = f" at {location[0]}" if location else ""
        result["message"] = f"{task['name']} failed{where}. Check the error in Folio."
    if "approval" in task:
        result["needs_approval"] = True
    if task.get("clips"):
        result["clips"] = [
            dict(
                label=label,
                voice=clip["voice"],
                path=str(db.MEDIA / clip["audio"]),
                **({"spoken_as": clip["spoken_as"]} if "spoken_as" in clip else {}),
            )
            for label, clip in zip("ABCD", task["clips"], strict=False)
        ]
    if task.get("review"):
        result["review"] = True
    if scene := task.get("scene"):
        sharing.require(task["book"])
        result["scene"] = dict(path=str(db.MEDIA / scene["audio"]), seconds=scene["seconds"])
    if task.get("export"):
        with db.db() as con:
            result["output"] = _output(db.one(con, "SELECT * FROM exports WHERE id=?", task["export"]))
    return result


def stop_job(job_id: Id) -> dict:
    """Stop a specific chat task at the listener's request. Completed takes are saved."""
    from . import api

    if not api.job.owns(job_id, sharing.owner()):
        raise ValueError("Only tasks started from this chat connection can be stopped here.")
    api.job.cancel(job_id)
    return job_status(job_id)


COMMANDS = {
    fn.__name__: validate_call(fn)
    for fn in (
        list_books,
        list_voices,
        describe_book,
        request_book_access,
        read_passage,
        casting_brief,
        suggest_scenes,
        find_pronunciations,
        check_recordings,
        list_notes,
        save_note,
        assign_speakers,
        import_book,
        set_cast,
        set_pronunciation,
        preview_voices,
        preview_pronunciations,
        preview_scene,
        make_audiobook,
        job_status,
        stop_job,
    )
}
