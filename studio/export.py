"""Publish a complete export folder only after every selected output succeeds."""

from __future__ import annotations

import csv
import html
import json
import re
import tempfile
from bisect import bisect_left, bisect_right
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


_CAPTION_CHARS = 72
_MIN_CAPTION_MS = 1200
# Also allow breaks in unspaced Chinese and Japanese, keeping punctuation attached.
_BREAK = re.compile(r" |(?<=[。！？；，、])(?=[^ 」』”’])|(?<=[一-鿿ぁ-ヿ])(?=[一-鿿ぁ-ヿ])")
_CLAUSE = re.compile(r"""[.!?…,:;—。！？；，、؟،؛।][”’"')\]」』]*$""")


def _caption_parts(text: str, duration: int) -> list[str]:
    if len(text) <= _CAPTION_CHARS or duration < 2 * _MIN_CAPTION_MS:
        return [text]
    original = text
    text = " ".join(text.split())
    if len(text) <= _CAPTION_CHARS:
        return [original]
    count = min((len(text) + _CAPTION_CHARS - 1) // _CAPTION_CHARS, duration // _MIN_CAPTION_MS)
    breaks = [m.start() for m in _BREAK.finditer(text)]
    parts = []
    start = 0
    # Search around evenly spaced targets so a late break cannot leave a tiny tail.
    margin = len(text) // (3 * count) if count == 2 else len(text) // (4 * count)
    for index in range(1, count):
        target = len(text) * index // count
        choices = breaks[bisect_left(breaks, target - margin) : bisect_right(breaks, target + margin)]
        if not choices:
            continue

        def score(pos, target=target):
            clause = _CLAUSE.search(text, max(0, pos - 6), pos)
            penalty = 0 if clause else 14 if text[pos] == " " else 19
            return abs(pos - target) + penalty

        cut = min(choices, key=score)
        parts.append(text[start:cut].strip())
        start = cut
    if not parts:
        return [original]
    parts.append(text[start:].strip())
    return parts


def _captions(text: str, start: int, end: int):
    parts = _caption_parts(text, end - start)
    # Without word timings, apportion time by character count. Clamp only when
    # needed to leave every split at least one readable interval.
    total = sum(map(len, parts))
    consumed = 0
    left = start
    for index, part in enumerate(parts, 1):
        consumed += len(part)
        right = end
        if index < len(parts):
            estimate = start + (end - start) * consumed // total
            latest = end - (len(parts) - index) * _MIN_CAPTION_MS
            right = min(latest, max(left + _MIN_CAPTION_MS, estimate))
        if len(parts) > 1 and len(part) > 42:
            spaces = [i for i, char in enumerate(part) if char == " "]
            if spaces:
                mid = min(spaces, key=lambda i: abs(2 * i - len(part)))
                part = part[:mid] + "\n" + part[mid + 1 :]
        yield left, right, part
        left = right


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
                start = ms(cue.start)
                end = max(ms(cue.end), start + 1)
                for left, right, caption in _captions(text, start, end):
                    number += 1
                    if vtt:
                        caption = html.escape(caption, quote=False)
                    else:
                        file.write(f"{number}\n")
                    file.write(f"{_timestamp(left, vtt)} --> {_timestamp(right, vtt)}\n{caption}\n\n")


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
