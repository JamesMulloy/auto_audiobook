"""Publish a complete export folder only after every selected output succeeds."""

from __future__ import annotations

import csv
import html
import json
import re
import tempfile
from pathlib import Path

from .export_audio import Progress, encode, ms, timeline
from .export_reader import write_reader

_AUDIO = {"m4b", "mp3", "chapters", "wav", "flac", "html"}
_TIMED = _AUDIO | {"srt", "vtt"}
_FORMATS = _TIMED | {"json", "csv"}


def _timestamp(value: int, vtt: bool) -> str:
    seconds, millis = divmod(value, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    separator = "." if vtt else ","
    return f"{hours:02}:{minutes:02}:{seconds:02}{separator}{millis:03}"


def _subtitles(chapters, path, status):
    vtt = path.suffix == ".vtt"
    with path.open("w", encoding="utf-8", newline="\n") as file:
        if vtt:
            file.write("WEBVTT\n\n")
        number = 0
        for chapter in chapters:
            status.check()
            for cue in chapter.cues:
                # A blank line ends a subtitle cue in both formats.
                text = "\n".join(s for s in cue.segment["text"].splitlines() if s.strip())
                if not text:
                    continue
                number += 1
                if vtt:
                    text = html.escape(text, quote=False)
                else:
                    file.write(f"{number}\n")
                start = _timestamp(ms(cue.start), vtt)
                end = _timestamp(max(ms(cue.end), ms(cue.start) + 1), vtt)
                file.write(f"{start} --> {end}\n{text}\n\n")


def _portable(obj):
    """Keep script fields and original text, excluding private local media paths."""
    if isinstance(obj, dict):
        return {
            key: _portable(value)
            for key, value in obj.items()
            if not (
                isinstance(value, Path)
                or (
                    isinstance(value, str)
                    and key not in {"text", "source", "original", "ipa", "fallback", "word"}
                    and re.match(r"^(?:[a-zA-Z]:[\\/]|/|\\\\)", value)
                )
            )
        }
    if isinstance(obj, (list, tuple)):
        return [_portable(x) for x in obj]
    return obj


def _script_json(book, folder, status):
    script = _portable(book)
    for name, data in [
        ("Dialogue", script),
        ("Characters", script.get("characters", script.get("actors", []))),
        ("Pronunciations", script.get("pronunciations", script.get("words", []))),
    ]:
        status.check()
        with (folder / f"{name}.json").open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.write("\n")


def _cell(value):
    # Protect imported text from being evaluated as a formula in spreadsheet apps.
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _script_csv(book, path, status):
    fields = [
        "id",
        "scene",
        "speaker",
        "text",
        "kind",
        "emotion",
        "delivery",
        "speed",
        "before",
        "pause",
        "confidence",
        "review",
        "locked",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["chapter", "chapter_title", "line", *fields])
        for chapter_no, chapter in enumerate(book["chapters"], 1):
            status.check()
            for number, line in enumerate(chapter["segments"], 1):
                writer.writerow(
                    [
                        chapter_no,
                        _cell(chapter.get("title")),
                        number,
                        *(_cell(line.get(k)) for k in fields),
                    ]
                )


def export_book(
    book: dict, destination: Path, formats: list[str], *, progress=None, cancelled=None
) -> list[Path]:
    """Write a new export directory, returning the published paths.

    Audio and timing use the already-rendered clips. JSON and CSV can be exported
    before rendering. Any exception, including cancellation, removes staging data.
    """
    selected = set(formats)
    if not selected:
        raise ValueError("Select an export format.")
    if selected - _FORMATS:
        raise ValueError("Unsupported export format: " + ", ".join(sorted(selected - _FORMATS)))
    if not book.get("chapters"):
        raise ValueError("Add a chapter to the book before exporting.")
    destination = Path(destination).absolute()
    if destination.exists():
        raise FileExistsError(f"Choose a new export folder. {destination.name} already exists.")

    status = Progress(progress, cancelled)
    status.update(0, "Preparing export", force=True)
    chapters = timeline(book, status) if selected & _TIMED else []
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".export-") as scratch:
        folder = Path(scratch) / "book"
        folder.mkdir()
        if selected & _AUDIO:
            outputs = encode(book, chapters, selected, folder, status)
            if "html" in selected:
                status.update(950, "Building read-along", force=True)
                write_reader(
                    book, chapters, outputs["mp3"].relative_to(folder), folder / "Read along.html"
                )
        if selected & {"srt", "vtt"}:
            subs = folder / "Subtitles"
            subs.mkdir()
            for fmt in sorted(selected & {"srt", "vtt"}):
                status.update(960, f"Writing {fmt.upper()} subtitles", force=True)
                _subtitles(chapters, subs / f"Audiobook.{fmt}", status)
        if selected & {"json", "csv"}:
            status.update(970, "Saving the script", force=True)
            script = folder / "Script"
            script.mkdir()
            if "json" in selected:
                _script_json(book, script, status)
            if "csv" in selected:
                _script_csv(book, script / "Dialogue.csv", status)

        files = [item.relative_to(folder) for item in folder.rglob("*") if item.is_file()]
        # A cancellation-aware job callback may raise. Finish those calls before
        # publishing the directory so the caller never loses track of an export.
        status.update(1000, "Finishing export", force=True)
        status.check()
        if destination.exists():
            raise FileExistsError(f"Choose a new export folder. {destination.name} already exists.")
        folder.rename(destination)
    return [destination / item for item in sorted(files, key=lambda p: (p.suffix != ".m4b", p))]
