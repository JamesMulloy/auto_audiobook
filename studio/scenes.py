"""Short cast previews using the same sample boundaries as chapter exports."""

import hashlib
import tempfile
import wave
from pathlib import Path

from . import audio, db, export_audio
from .export_audio import RATE


def select_scene(book: str, first_line: str, count: int) -> list[dict]:
    if not all(isinstance(value, str) and value.strip() for value in (book, first_line)):
        raise ValueError("Choose a book and a starting line ID.")
    if type(count) is not int or not 1 <= count <= 12:
        raise ValueError("Choose between 1 and 12 script lines.")
    with db.db() as con:
        lines = db.rows(
            con,
            """SELECT l.*, c.idx AS number, c.title
               FROM lines start JOIN chapters c ON c.id=start.chapter
               JOIN lines l ON l.chapter=c.id
               WHERE c.book=? AND start.id=? AND (l.idx,l.rowid)>=(start.idx,start.rowid)
               ORDER BY l.idx,l.rowid LIMIT ?""",
            book,
            first_line,
            count,
        )
    if not lines:
        raise ValueError("Choose a starting line in this book.")
    if len(lines) != count:
        raise ValueError("Choose fewer lines to stay within this chapter.")
    spoken = [line for line in lines if line["kind"] != "silence"]
    if not spoken:
        raise ValueError("Include at least one spoken line.")
    if sum(len(line["text"]) for line in spoken) > 3000:
        raise ValueError("Choose at most 3,000 spoken characters.")
    return lines


def _digest(blocks, check, output=None):
    digest = hashlib.sha256(b"folio-scene-pcm16-mono-24000\0")
    for block in blocks:
        check()
        digest.update(block)
        if output is not None:
            output.writeframesraw(block)
    return digest.hexdigest()


def _cached(path, frames, check):
    if path.is_symlink() or not path.is_file():
        return False
    try:
        with wave.open(str(path), "rb") as wav:
            if wav.getparams()[:4] != (1, 2, RATE, frames):
                return False
            return _digest(iter(lambda: wav.readframes(32768), b""), check) == path.stem
    except InterruptedError:
        raise
    except (OSError, EOFError, ValueError, wave.Error, RuntimeError):
        return False


def mix_scene(lines: list[dict], check) -> dict:
    segments = []
    for line in lines:
        check()
        if line["kind"] == "silence":
            segments.append(line)
            continue
        name = line.get("audio")
        if audio.take_duration(name) is None:
            raise ValueError("Record each spoken line with valid audio before mixing the scene.")
        segments.append(dict(line, audio=db.MEDIA / name))

    chapters = export_audio.timeline(
        {"chapters": [{"segments": segments}]}, export_audio.Progress(None, None)
    )
    frames = chapters[0].end
    if frames > 300 * RATE:
        raise ValueError("Choose a shorter scene. Previews are limited to five minutes.")

    # A regenerated take can keep its filename and duration while its samples change.
    key = _digest(export_audio._pcm(chapters), check)
    target = db.MEDIA / (key + ".wav")
    result = dict(audio=target.name, seconds=frames / RATE)
    if _cached(target, frames, check):
        return result

    check()
    with tempfile.TemporaryDirectory(dir=db.MEDIA) as folder:
        pending = Path(folder) / target.name
        with wave.open(str(pending), "wb") as wav:
            wav.setparams((1, 2, RATE, frames, "NONE", "not compressed"))
            if _digest(export_audio._pcm(chapters), check, wav) != key:
                raise ValueError("Audio changed during mixing. Preview the scene again.")
        check()
        pending.replace(target)
    return result
