"""One writer for long-running operations. Completed takes survive a stop or crash."""

import io
import json
import logging
import re
import threading
import time
from collections import deque

from PIL import Image, ImageOps

from . import analysis, audio
from .db import MEDIA, ORIGINALS, add, db, export_folder, one, project, save_book, select_lines, uid
from .importer import import_book


class Job:
    def __init__(self):
        self.guard = threading.RLock()
        self.stop = threading.Event()
        self.data = {"state": "idle"}
        self.history = deque(maxlen=32)
        self._owners = deque(maxlen=self.history.maxlen + 1)
        self.revision = 0
        self.decision = threading.Event()

    @property
    def active(self):
        return self.data["state"] in ("running", "stopping")

    def status(self, id=""):
        with self.guard:
            if not id or id == self.data.get("id"):
                return dict(self.data, assistantRevision=self.revision)
            for item in self.history:
                if item["id"] == id:
                    return dict(item, assistantRevision=self.revision)
        raise ValueError("Task not found. Check the book for saved recordings and exports.")

    def owns(self, id, client):
        with self.guard:
            return (id, client) in self._owners

    def start(self, name, book, func, *, assistant=False, client=""):
        with self.guard:
            self.ensure_idle()
            if "id" in self.data:
                self.history.append(self.data)
            self.stop.clear()
            self.data = dict(
                id=uid(),
                name=name,
                assistant=assistant,
                state="running",
                book=book,
                done=0,
                total=0,
                message="Getting ready…",
                started=time.time(),
                seconds=0,
            )
            if assistant:
                self._owners.append((self.data["id"], client))
            threading.Thread(target=self._go, args=(func,), name=name, daemon=True).start()
            return self.data.copy()

    def ensure_idle(self):
        if self.active:
            raise ValueError("Wait for the current task to finish or stop it before editing.")

    def _go(self, func):
        try:
            result = func(self) or {}
            update = {"state": "done", "message": "Finished", **result}
        except InterruptedError:
            update = dict(state="stopped", message="Stopped. Completed work is saved.")
        except Exception as exc:
            logging.exception("Task failed")
            update = dict(state="error", message=str(exc)[:600] or "Could not finish this task.")
        with self.guard:
            if self.data["assistant"] and self.data["name"] != "Voice preview":
                self.revision += 1
            self.data.update(**update, ended=time.time())

    def request_approval(self, message, usage=None):
        """Only the desktop window can answer. Never carry approval into the next job."""
        with self.guard:
            self.check()
            self.decision.clear()
            self.data.update(
                message="Waiting for your approval in Folio.",
                approval=dict(message=message, **(usage or {"ids": []})),
            )
        accepted = self.decision.wait(timeout=600)
        with self.guard:
            self.data.pop("approval", None)
            self.check()
            if not accepted:
                raise ValueError("Approval timed out in Folio. Ask to try again.")
            self.data["message"] = "Getting ready…"

    def approve(self, id, allow):
        with self.guard:
            if self.data.get("id") != id or "approval" not in self.data:
                raise ValueError("That request is no longer waiting for approval.")
            self.data.pop("approval")
            if not allow:
                self.stop.set()
            self.decision.set()

    def check(self):
        if self.stop.is_set():
            raise InterruptedError()

    def progress(self, done, total, message):
        self.check()
        self.data.update(done=done, total=total, message=message)

    def completed(self, seconds):
        self.data["seconds"] += seconds
        self.data["done"] += 1

    def cancel(self, id=""):
        with self.guard:
            if id and id != self.data.get("id"):
                raise ValueError("That task is no longer running.")
            if self.active:
                self.data["state"] = "stopping"
                self.stop.set()
                self.data.pop("approval", None)
                self.decision.set()
            return self.data.copy()


job = Job()


def cover_image(content):
    name = uid() + ".jpg"
    with Image.open(io.BytesIO(content)) as im:
        if im.width * im.height > 50_000_000:
            raise ValueError("Choose a smaller cover image.")
        im.thumbnail((1600, 1600))
        ImageOps.exif_transpose(im).convert("RGB").save(MEDIA / name, quality=93)
    return name


def ingest(file, title, author, series, profile, job, illustration=None, *, paragraphs=False):
    book = uid()
    try:
        job.progress(0, 0, "Reading the book and finding speakers…")
        data = import_book(file, profile=profile, progress=job.progress, paragraphs=paragraphs)
        if illustration and illustration.is_file():
            data["cover"] = illustration.read_bytes()
        if data["title"] == file.stem and file.stem == "Pasted text":
            if data["chapters"][0]["title"] == file.stem:
                data["chapters"][0]["title"] = title.strip() or "Chapter 1"
            data["title"] = data["chapters"][0]["title"]
        cover = ""
        if data.get("cover"):
            try:
                cover = cover_image(data["cover"])
            except (OSError, ValueError, Image.DecompressionBombError):
                data["warnings"].append(
                    "The supplied cover could not be read. Add a new one in Book details."
                )
        job.progress(0, 0, "Saving your original and the editable script…")
        file.replace(ORIGINALS / (book + file.suffix.lower()))
        save_book(data, title, author, series, profile, book, cover)
        return dict(book=book, message="Your script and cast are ready.")
    finally:
        file.unlink(missing_ok=True)
        file.parent.rmdir()


def publish(info, lines, formats, job, chapter=""):
    from .export import export_book

    job.progress(0, 0, "Preparing files…")
    data = {k: info[k] for k in ("id", "title", "author", "series", "profile", "language")}
    data.update(
        cover=str(MEDIA / info["cover"]) if info["cover"] else "",
        solo=info["solo"],
        characters=info["actors"],
        pronunciations=info["words"],
    )
    index = {
        c["id"]: dict(title=c["title"], segments=[])
        for c in info["chapters"]
        if not chapter or c["id"] == chapter
    }
    for line in lines:
        index[line["chapter"]]["segments"].append(
            {**line, "audio": str(MEDIA / line["audio"]) if line["audio"] else ""}
        )
    data["chapters"] = list(index.values())
    if chapter:
        data["title"] += " - " + index[chapter]["title"]
    slug = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", data["title"])[:55].rstrip(". ")
    name = (slug or "Audiobook") + time.strftime(" - %Y-%m-%d %H.%M.%S")
    destination = export_folder()
    folder = destination / name
    if folder.exists():
        folder = destination / (name + " " + uid()[:4])
    files = export_book(data, folder, formats, progress=job.progress, cancelled=job.stop.is_set)
    export_id = uid()
    with db() as con:
        add(
            con,
            "exports",
            dict(
                id=export_id,
                book=info["id"],
                name=name,
                time=time.time(),
                path=str(folder),
                files=json.dumps([str(f.relative_to(folder)) for f in files]),
            ),
        )
    return dict(
        message=f"Saved {len(files)} file{'s' if len(files) != 1 else ''} to {folder.name}.",
        export=export_id,
    )


def perform(action, job):
    if action.kind in ("analyze", "test") and action.provider not in action.confirmed:
        raise ValueError("Confirm the selected connection first.")
    if action.kind == "analyze":
        from . import engines

        engines.release()
        return analysis.analyze(action.book, action.chapter, action.provider, action.flags, job)
    if action.kind == "test":
        from .providers import lookup, voice_names

        p = lookup(action.provider)
        if p.kind == "analysis":
            return analysis.test(p)
        return audio.preview(
            {},
            f"external:{p.id}:{voice_names(p)[0]}",
            "The sun was just rising over the hills.",
            action.confirmed,
            fresh=True,
            check=job.check,
        )
    if action.kind == "design":
        if not action.name.strip() or not action.description.strip() or not action.text.strip():
            raise ValueError("Enter a name, voice description and audition text.")
        return audio.add_voice(
            action.name,
            action.description,
            action.text,
            language=action.language,
            seed=action.seed,
            design_engine=action.design_engine,
        )
    info = project(action.book) if action.book else {}
    if action.kind == "preview":
        sample = None
        if action.word:
            sample = dict(word=action.word, ipa=action.ipa, fallback=action.fallback, actor="", line="")
        return audio.preview(
            info,
            action.voice,
            action.text,
            action.confirmed,
            action.actor,
            action.line,
            sample,
            action.rate,
            action.direction,
            audition=action.audition,
            check=job.check,
        )
    if not info:
        raise ValueError("Open a book first.")
    if action.kind == "scene":
        from . import scenes

        lines = scenes.select_scene(action.book, action.line, action.limit)
        audio.render(info, lines, action.confirmed, job)
        job.check()
        sample = scenes.mix_scene(lines, job.check)
        return dict(message="Scene preview", audio=sample["audio"])
    with db() as con:
        if action.line:
            lines = [
                one(
                    con,
                    "SELECT l.*,c.idx AS number FROM lines l JOIN chapters c ON c.id=l.chapter WHERE l.id=? AND c.book=?",
                    action.line,
                    action.book,
                )
            ]
        else:
            lines = select_lines(con, action.book, chapter=action.chapter, limit=action.limit or -1)[
                "items"
            ]
    if not lines:
        raise ValueError("No lines found for this selection.")
    if action.kind == "audit":
        return audit(lines, job)
    if action.kind in ("record", "retake"):
        if action.kind == "retake" and not action.line:
            raise ValueError("Select one line to retake.")
        return audio.render(info, lines, action.confirmed, job, action.kind == "retake")
    if not action.formats or action.line or action.limit:
        raise ValueError("Choose a book or chapter and at least one output format.")
    if set(action.formats) - {"csv", "json"}:
        audio.render(info, lines, action.confirmed, job)
        if action.check_speech:
            audit(lines, job)
            flagged = sum(bool(line["issue"]) for line in lines)
            if flagged:
                return dict(
                    review=True,
                    message=f"Export paused. Check {flagged} flagged recording{'s' if flagged != 1 else ''}, or uncheck speech review to export as-is.",
                )
    return publish(info, lines, action.formats, job, action.chapter)


def audit(lines, job):
    from . import engines

    with db() as con:
        checked = set(tuple(x) for x in con.execute("SELECT line,audio FROM audits"))
    pending = [line for line in lines if line["audio"] and (line["id"], line["audio"]) not in checked]
    flagged = 0
    for i, line in enumerate(pending):
        job.progress(i, len(pending), f"Checking chapter {line['number']} · Line {line['idx']}")
        issue = engines.audit(line["text"], MEDIA / line["audio"])
        with db() as con:
            if issue:
                line["issue"] = issue
                con.execute("UPDATE lines SET issue=? WHERE id=?", (issue, line["id"]))
                flagged += 1
            con.execute("INSERT INTO audits VALUES(?,?)", (line["id"], line["audio"]))
    return dict(
        message=f"Checked {len(pending):,} recordings. Flagged {flagged:,} for review."
        if pending
        else "No new recordings to check."
    )
