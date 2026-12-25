"""Sample-accurate timing, streaming loudness measurement and FFmpeg encoding."""

from __future__ import annotations

import re
import subprocess
import tempfile
import time
import wave
from contextlib import contextmanager
from dataclasses import dataclass

from PIL import Image, ImageOps

RATE = 24_000
_FRAMES_PER_MS = RATE // 1000
_SILENCE = bytes(64 * 1024)
_PCM_INPUT = ["-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0"]
_CODECS = {
    "m4b": [
        "-c:a",
        "aac",
        "-b:a",
        "80k",
        "-metadata",
        "media_type=2",
        "-movflags",
        "+faststart",
        "-f",
        "ipod",
    ],
    "mp3": ["-c:a", "libmp3lame", "-b:a", "96k", "-id3v2_version", "3"],
    "flac": ["-c:a", "flac", "-sample_fmt", "s16"],
    "wav": ["-c:a", "pcm_s16le", "-rf64", "auto"],
}


class Progress:
    def __init__(self, progress, cancelled):
        self.progress = progress
        self.cancelled = cancelled
        self.last = 0.0

    def check(self):
        if self.cancelled and self.cancelled():
            raise InterruptedError("Export cancelled")

    def update(self, done: float, message: str, *, force=False):
        self.check()
        now = time.monotonic()
        if self.progress and (force or now - self.last > 0.15):
            self.progress(int(done), 1000, message)
            self.last = now


def ms(frames: int) -> int:
    return (frames + _FRAMES_PER_MS // 2) // _FRAMES_PER_MS


@dataclass(slots=True)
class Cue:
    segment: dict
    start: int  # frames from the beginning of the book, excluding leading silence
    end: int


@dataclass(slots=True)
class Chapter:
    title: str
    start: int  # includes the first line's leading silence
    end: int
    cues: list[Cue]


def _name(line):
    return str(line.get("text") or line.get("id") or "Untitled line")[:75]


@contextmanager
def _clip(line):
    try:
        with wave.open(str(line["audio"]), "rb") as wav:
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, RATE):
                raise ValueError(f"Render this line again in 24 kHz mono 16-bit PCM — {_name(line)}")
            if not wav.getnframes():
                raise ValueError(f"Audio is empty. Render this line again — {_name(line)}")
            yield wav
    except (FileNotFoundError, PermissionError, EOFError, wave.Error) as exc:
        raise ValueError(f"Cannot read the audio. Render this line again — {_name(line)}") from exc


def timeline(book: dict, status: Progress) -> list[Chapter]:
    """Accumulate integer frames. Rounding each clip to milliseconds causes drift."""
    chapters = []
    position = count = 0
    total = sum(len(ch["segments"]) for ch in book["chapters"])
    for index, chapter in enumerate(book["chapters"], 1):
        title = chapter.get("title") or f"Chapter {index}"
        cues = []
        start = position
        for line in chapter["segments"]:
            before, after = int(line.get("before") or 0), int(line.get("pause") or 0)
            if min(before, after) < 0:
                raise ValueError(f"A pause must be zero or longer — {_name(line)}")
            position += before * _FRAMES_PER_MS
            if line.get("kind") != "silence":
                if not line.get("audio"):
                    raise ValueError(
                        f"Render all lines before exporting. Missing audio in {title} — {_name(line)}"
                    )
                with _clip(line) as wav:
                    end = position + wav.getnframes()
                cues.append(Cue(line, position, end))
                position = end
            position += after * _FRAMES_PER_MS
            count += 1
            status.update(100 * count / total, f"Checking audio · {title}")
        if ms(position) <= ms(start):
            raise ValueError(f"Add audio or a pause to the empty chapter “{title}” before exporting.")
        chapters.append(Chapter(title, start, position, cues))
    return chapters


def _pcm(chapters):
    """Yield bounded chunks, even when a silence or custom recording lasts hours."""

    def quiet(frames):
        left = 2 * frames
        while left:
            chunk = _SILENCE[:left]
            yield chunk
            left -= len(chunk)

    for chapter in chapters:
        offset = chapter.start
        for cue in chapter.cues:
            yield from quiet(cue.start - offset)
            with _clip(cue.segment) as wav:
                remaining = 2 * (cue.end - cue.start)
                if 2 * wav.getnframes() != remaining:
                    raise ValueError("Audio changed during export. Start the export again.")
                while remaining:
                    data = wav.readframes(32768)
                    if not data or len(data) % 2:
                        raise ValueError(
                            f"Audio was cut short. Render this line again — {_name(cue.segment)}"
                        )
                    yield data
                    remaining -= len(data)
            offset = cue.end
        yield from quiet(chapter.end - offset)


def _stream(chapters, options, status: Progress, start, length, message, *, measure=False):
    status.update(start, message, force=True)
    frames = chapters[-1].end - chapters[0].start
    args = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-nostats",
        "-loglevel",
        "info" if measure else "error",
        "-xerror",
        *_PCM_INPUT,
        *options,
    ]
    # A file keeps even a very noisy encoder from blocking the PCM writer on stderr.
    with tempfile.TemporaryFile() as log:
        try:
            process = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except FileNotFoundError as exc:
            raise RuntimeError("Install FFmpeg and restart the app to export audio.") from exc
        sent = 0
        try:
            with process.stdin:
                for chunk in _pcm(chapters):
                    process.stdin.write(chunk)
                    sent += len(chunk) // 2
                    status.update(start + length * sent / frames, message)
            while process.poll() is None:
                status.check()
                try:
                    process.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    pass
        except BrokenPipeError:
            process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        log.seek(max(0, log.tell() - 4096))
        report = log.read().decode("utf-8", "replace")
    if process.returncode or sent != frames:
        raise RuntimeError(f"FFmpeg could not finish the export. {report.strip()[-1000:]}")
    return report


def _gain(report: str) -> float:
    level = re.search(r"\bI:\s+([-\d.inf]+) LUFS", report)
    peaks = re.findall(r"Peak:\s+([-\d.inf]+) dBFS", report)
    if not level or not peaks:
        raise RuntimeError("FFmpeg could not measure the loudness of this book.")
    # One static gain for every output preserves changes in delivery between lines.
    # Very short recordings and silence have no integrated loudness measurement.
    loudness = float(level[1])
    desired = min(-19.0 - loudness, 15.0) if loudness > -70 else 0.0
    # Leave headroom for reconstructed peaks between samples, too.
    return min(desired, -3.0 - max(map(float, peaks)))


def _filename(title: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", title)
    name = " ".join(name.split())[:72].strip(". ") or "Audiobook"
    if re.fullmatch(r"CON|PRN|AUX|NUL|(?:COM|LPT)[1-9¹²³]", name.split(".")[0].strip(), re.IGNORECASE):
        name = "_" + name
    return name


def _cover(source, folder):
    dest = folder / "Cover.jpg"
    try:
        with Image.open(source) as image:
            image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
            rgba = ImageOps.exif_transpose(image).convert("RGBA")
            background = Image.new("RGB", rgba.size, "white")
            background.paste(rgba, mask=rgba.getchannel("A"))
            background.save(dest, quality=92)
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError(
            "The cover could not be opened. Replace or remove it and export again."
        ) from exc
    return dest


def _tag(value):
    return " ".join((value or "").replace("\0", " ").split())


def _chapter_file(chapters, path):
    overrides = []
    with path.open("w", encoding="utf-8", newline="\n") as file:
        file.write(";FFMETADATA1\n")
        for index, chapter in enumerate(chapters):
            title = _tag(chapter.title) or f"Chapter {index + 1}"
            file.write(
                f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={ms(chapter.start)}\nEND={ms(chapter.end)}\n"
            )
            # Even an escaped final backslash continues onto the next [CHAPTER]
            # in FFmetadata. Pass only these exceptional titles on the command line.
            if title.endswith("\\"):
                overrides.extend([f"-metadata:c:{index}", f"title={title}"])
            else:
                escaped = re.sub(r"([\\;=#])", r"\\\1", title)
                file.write(f"title={escaped}\n")
    return overrides


def _options(book, gain, cover, markers, outputs, *, chapter=None, track=None, overrides=()):
    args = []
    if markers:
        args += ["-f", "ffmetadata", "-i", str(markers)]
    if cover:
        args += ["-i", str(cover)]
    title = _tag(book["title"]) or "Audiobook"
    author = _tag(book.get("author"))
    series = _tag(book.get("series"))
    tags = {
        "genre": "Audiobook",
        "title": chapter or title,
        "album": title,
        "artist": author,
        "album_artist": author,
        "grouping": series,
        "track": track,
    }
    if series:
        tags["comment"] = f"Series — {series}"
    for fmt, path in outputs.items():
        chapter_map = "1" if markers and fmt in {"m4b", "mp3"} else "-1"
        args += [
            "-map",
            "0:a",
            "-map_metadata",
            chapter_map,
            "-map_chapters",
            chapter_map,
            "-af",
            f"volume={gain:.4f}dB",
        ]
        if chapter_map != "-1":
            args.extend(overrides)
        if cover and fmt != "wav":
            args += [
                "-map",
                "2:v" if markers else "1:v",
                "-c:v",
                "copy",
                "-disposition:v",
                "attached_pic",
                "-metadata:s:v",
                "title=Cover",
                "-metadata:s:v",
                "comment=Cover (front)",
            ]
        for key, value in tags.items():
            if value:
                args += ["-metadata", f"{key}={value}"]
        args += [*_CODECS[fmt], str(path)]
    return args


def encode(book, chapters, formats, folder, status):
    """Reuse the same stream for every complete-book output, without a scratch WAV."""
    report = _stream(
        chapters,
        ["-af", "ebur128=peak=sample+true:framelog=verbose", "-f", "null", "-"],
        status,
        100,
        180,
        "Measuring loudness",
        measure=True,
    )
    gain = _gain(report)
    audio = folder / "Audiobook"
    audio.mkdir()
    cover = _cover(book["cover"], audio) if book.get("cover") else None
    title = _filename(book["title"])
    outputs = {fmt: audio / f"{title}.{fmt}" for fmt in _CODECS if fmt in formats}
    if "html" in formats:
        outputs.setdefault("mp3", audio / f"{title}.mp3")
    split = "chapters" in formats
    point = 280
    if outputs:
        markers = folder.parent / "chapters.ffmeta"
        overrides = _chapter_file(chapters, markers)
        length = 480 if split else 670
        args = _options(book, gain, cover, markers, outputs, overrides=overrides)
        _stream(chapters, args, status, point, length, "Encoding the audiobook")
        point += length
    if split:
        tracks = folder / "Chapters"
        tracks.mkdir()
        digits = max(2, len(str(len(chapters))))
        per_frame = (950 - point) / chapters[-1].end
        for n, ch in enumerate(chapters, 1):
            name = f"{n:0{digits}} - {_filename(ch.title)}.mp3"
            args = _options(
                book,
                gain,
                cover,
                None,
                {"mp3": tracks / name},
                chapter=_tag(ch.title) or f"Chapter {n}",
                track=f"{n}/{len(chapters)}",
            )
            _stream(
                [ch],
                args,
                status,
                point + ch.start * per_frame,
                (ch.end - ch.start) * per_frame,
                f"Encoding chapter {n} of {len(chapters)}",
            )
    return outputs
