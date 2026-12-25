"""Performances and immutable, content-addressed WAV takes."""

import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import wave
from itertools import chain, groupby
from pathlib import Path

import numpy as np
import soundfile as sf

from . import openrouter_speech, providers
from .db import MEDIA, change, db, local_voices, one, touch, uid
from .parsing import split_long
from .pronunciation import Lexicon


def take_duration(name: str) -> float | None:
    """Check a finished take using the same PCM reader as export and speech review."""
    if not name or Path(name).name != name or not name.endswith(".wav"):
        return None
    path = MEDIA / name
    try:
        if path.is_symlink():
            return None
        with wave.open(str(path), "rb") as wav:
            frames = wav.getnframes()
            if wav.getparams()[:3] != (1, 2, 24000) or not 1200 <= frames <= 300 * 24000:
                return None
            # Headers can still describe the original length after a partial copy.
            wav.setpos(frames - 1)
            if len(wav.readframes(1)) != 2:
                return None
            wav.rewind()
            # Use the speech checker's silence threshold and stop at the first audible block.
            while block := wav.readframes(4096):
                pcm = np.frombuffer(block, dtype="<i2")
                if pcm.max() >= 10 or pcm.min() <= -10:
                    return frames / 24000
    except (OSError, EOFError, ValueError, wave.Error, RuntimeError):
        # wave's chunk reader raises RuntimeError for invalid chunk offsets.
        return None
    return None


def catalog():
    with db() as con:
        items = local_voices(con)
    for p in providers.get_connections():
        if p["kind"] == "speech":
            for name in providers.voice_names(providers.Connection(**p)):
                items.append(
                    dict(
                        id=f"external:{p['id']}:{name}",
                        name=openrouter_speech.voice_label(p["model"], name)
                        if p["adapter"] == "openrouter"
                        else name,
                        engine=p["name"],
                        detail=p["model"],
                        available=True,
                    )
                )
    return items


def convert(source, dest, speed=1, clip=False):
    args = [
        "ffmpeg",
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-y",
        *([] if clip else ["-xerror", "-err_detect", "explode"]),
        "-protocol_whitelist",
        "file,pipe",
        "-format_whitelist",
        "wav,mp3,flac,ogg,mov,matroska,webm,aac,aiff",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-vn",
    ]
    if speed != 1:
        args += ["-af", f"atempo={max(0.5, min(2, speed))}"]
    # Keep enough excess to detect an overrun instead of publishing a cut-off line.
    args += ["-t", "25" if clip else "301", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(dest)]
    r = subprocess.run(args, capture_output=True, timeout=90, creationflags=providers.HIDDEN)
    if r.returncode:
        raise ValueError("Couldn’t decode the recording. Check the audio format and voice settings.")


def _read_samples(source, clip=False):
    samples, _ = sf.read(source, dtype="float32", frames=25 * 24000 if clip else 300 * 24000 + 1)
    if len(samples) > 300 * 24000:
        raise ValueError("The recording exceeded five minutes. Split the line or try another voice.")
    if (
        len(samples) < (24000 if clip else 1200)
        or not np.isfinite(samples).all()
        or np.max(np.abs(samples)) < 0.001
    ):
        raise ValueError(
            "The voice returned silence or an unusably short clip. Try another voice or longer text."
        )
    return samples


def _check_wav_length(source):
    """libsndfile reports only the frames it can read, even for incomplete WAVs."""
    with source.open("rb") as stream:
        header = stream.read(12)
        if header[:4] != b"RIFF" or header[8:] != b"WAVE":
            return  # Provider responses can be other formats despite the .wav suffix.
        end = os.fstat(stream.fileno()).st_size
        while stream.tell() + 8 <= end:
            chunk = stream.read(8)
            size = int.from_bytes(chunk[4:], "little")
            if chunk[:4] == b"data":
                # Streaming encoders can use UINT32_MAX for an unknown length.
                if size != 0xFFFFFFFF and stream.tell() + size > end:
                    raise ValueError("The voice returned a truncated WAV recording. Try again.")
                return
            stream.seek(size + size % 2, os.SEEK_CUR)


def finish(source, dest, speed=1, clip=False):
    _check_wav_length(source)
    try:
        spec = sf.info(source)
    except sf.LibsndfileError:
        spec = None
    if not spec or spec.samplerate != 24000 or spec.channels != 1 or speed != 1:
        converted = source.parent / "converted.wav"
        convert(source, converted, speed, clip)
        source = converted
    samples = _read_samples(source, clip)
    # Short fades avoid clicks where the book cuts between speakers.
    fade = np.linspace(0, 1, 120, dtype=np.float32)
    samples[:120] *= fade
    samples[-120:] *= fade[::-1]
    peak = float(np.max(np.abs(samples)))
    if peak < 0.001:
        raise ValueError("The voice returned silence. Try another voice or longer text.")
    rms = float(np.sqrt(np.mean(samples * samples)))
    samples *= min(0.94 / peak, 0.115 / rms, 4.0)
    wav = source.parent / "finished.wav"
    sf.write(wav, samples, 24000, subtype="PCM_16")
    os.replace(wav, dest)
    return len(samples) / 24000


def _connected(connection, voice, text, instructions, language, raw, *, check=None):
    limit = connection.speech.maxCharacters if connection.speech else None
    if not limit or len(text) <= limit:
        if check:
            check()
        providers.speak(connection, voice, text, instructions, language, raw)
        return

    # Some speech models accept less text than one Folio script line.
    part = raw.with_name("part.wav")
    decoded = raw.with_name("decoded.wav")
    with sf.SoundFile(raw, "w", samplerate=24000, channels=1, subtype="PCM_16") as take:
        for piece in split_long(text, limit):
            if check:
                check()
            providers.speak(connection, voice, piece, instructions, language, part)
            if check:
                check()
            _check_wav_length(part)
            convert(part, decoded)
            take.write(_read_samples(decoded))


def speak(voice, text, instructions, language, speed, seed, ipa, confirmed, fresh=False, *, check=None):
    from . import engines

    if check:
        check()
    connection = None
    if voice.startswith("external:"):
        _, pid, external = voice.split(":", 2)
        if pid not in confirmed:
            raise ValueError("Confirm this voice connection before sending text.")
        connection = providers.lookup(pid)
        if connection.kind != "speech":
            raise ValueError("Choose a speech connection.")
    fingerprint = [
        3,
        voice,
        text,
        instructions,
        language,
        speed,
        seed,
        ipa,
        providers.fingerprint(connection) if connection else "",
    ]
    engine, _, key = voice.partition(":")
    if engine in ("breeze", "fish") and not key.startswith("library:"):
        from .narrators import reference

        ref, prompt = reference(engine, key)
        fingerprint.extend([ref.stat().st_mtime_ns, prompt])
    if fresh:
        fingerprint.append(uid())
    name = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest() + ".wav"
    out = MEDIA / name
    while os.path.lexists(out):
        seconds = take_duration(name)
        if seconds is not None:
            return name, seconds
        # A damaged file may also belong to a locked line. Leave it in place
        # and use the same recovery key on subsequent requests and restarts.
        name = hashlib.sha256(name.encode()).hexdigest() + ".wav"
        out = MEDIA / name
    with tempfile.TemporaryDirectory(dir=MEDIA) as tmp:
        raw = Path(tmp) / "raw.wav"
        if connection:
            _connected(connection, external, text, instructions, language, raw, check=check)
        else:
            kwargs = {}
            saved = key if engine in ("breeze", "fish") else voice
            if saved.startswith("library:"):
                with db() as con:
                    v = one(con, "SELECT * FROM voices WHERE id=?", saved)
                ref = (MEDIA / v["audio"]).resolve()
                if ref.parent != MEDIA.resolve() or not ref.is_file():
                    raise ValueError("Voice sample missing. Import the recording again.")
                kwargs.update(reference=ref, transcript=v["transcript"] or "")
            elif ipa:
                kwargs["ipa"] = ipa
            if check:
                check()
            engines.synthesize(
                voice, text, raw, instruct=instructions, language=language, seed=seed, **kwargs
            )
        if check:
            check()
        staged = Path(tmp) / "take.wav"
        seconds = finish(raw, staged, speed)
        if check:
            check()
        # A missing file may have been reviewed under this same name on several lines.
        # Commit invalidation before the replacement becomes visible to cache readers.
        with db() as con:
            con.execute("DELETE FROM audits WHERE audio=?", (name,))
        if check:
            check()
        os.replace(staged, out)
    return name, seconds


def add_voice(
    name, description, transcript, path=None, language="English", seed=42, design_engine="qwen"
):
    from . import engines

    key = uid()
    out = MEDIA / (key + ".wav")
    with tempfile.TemporaryDirectory(dir=MEDIA) as tmp:
        if not path:
            path = Path(tmp) / "design.wav"
            engines.design(
                description, transcript, path, seed=seed, language=language, engine=design_engine
            )
            if design_engine == "breeze" and sf.info(path).duration > 25:
                raise ValueError("The audition ran over 25 seconds. Try a shorter script.")
        else:
            import shutil

            path = Path(shutil.copyfile(path, Path(tmp) / "reference.wav"))
        finish(path, out, clip=True)
    with db() as con:
        add_id = "library:" + key
        con.execute(
            "INSERT INTO voices VALUES(?,?,?,?,?)", (add_id, name, description, transcript, out.name)
        )
    return dict(voice=add_id, audio=out.name, message=f"{name} is in your voice library.")


def _recording_order(lines, actors):
    """Load each large model once per chapter. Keep provider calls in script order."""
    for _, chapter in groupby(lines, key=lambda line: line["number"]):
        queue = list(chapter)
        slots, groups = [], {}
        for i, line in enumerate(queue):
            engine = actors[line["speaker"]]["voice"].partition(":")[0]
            if engine in {"breeze", "fish", "qwen", "library"}:
                slots.append(i)
                groups.setdefault("qwen" if engine == "library" else engine, []).append(line)
        for i, line in zip(slots, chain.from_iterable(groups.values()), strict=True):
            queue[i] = line
        yield from queue


def render(project, lines, confirmed, job, retake=False):
    actors = {a["name"]: a for a in project["actors"]}
    if project.get("solo"):
        # Keep the line's speaker for script labels and character-specific pronunciations.
        actors = dict.fromkeys(actors, actors["Narrator"])
    lex = Lexicon(project["words"])
    spoken = [line for line in lines if line["kind"] != "silence"]
    todo = []
    checked = {}
    for line in spoken:
        job.check()
        name = line["audio"]
        if not retake and name:
            if name not in checked:
                checked[name] = take_duration(name)
            if checked[name] is not None:
                continue
        if line["locked"]:
            raise ValueError(
                f"Chapter {line['number']}, line {line['idx']} is locked. "
                "Unlock the selected line before recording a new take."
            )
        todo.append(line)
    for line in todo:
        v = actors[line["speaker"]]["voice"]
        if v.startswith("external:") and v.split(":", 2)[1] not in confirmed:
            raise ValueError("Confirm all selected voice connections before recording.")
    with db() as con:
        for i, line in enumerate(_recording_order(todo, actors)):
            job.progress(
                i, len(todo), f"Chapter {line['number']} · Line {line['idx']} · {line['speaker']}"
            )
            actor = actors[line["speaker"]]
            voice = actor["voice"]
            text, ipa = lex.apply(line, voice.startswith("mesmer:"))
            # Qwen sometimes continues a title past its final word without a stop.
            if (
                line["kind"] == "heading"
                and voice.startswith(("qwen:", "library:"))
                and text.rstrip()[-1:].isalnum()
            ):
                text = text.rstrip() + (
                    "。" if project["language"].lower() in ("chinese", "japanese") else "."
                )
            controls = [actor["direction"], line["delivery"], line["emotion"]]
            instructions = ", ".join(
                x.strip() for x in controls if x and x.lower() not in ("neutral", "natural", "normal")
            )
            take = line["take"] + int(retake)
            # Repairing a lost retake must not resurrect the original rejected recording.
            fresh = retake or bool(line["audio"] and line["take"])
            speed = round(actor["rate"] * line["speed"], 3)
            if voice.startswith("mesmer:") and line["delivery"] == "whisper":
                speed *= 0.93
            try:
                name, seconds = speak(
                    voice,
                    text,
                    instructions,
                    project["language"],
                    speed,
                    secrets.randbelow(2**31) if fresh else 42,
                    ipa,
                    confirmed,
                    fresh=fresh,
                    check=job.check,
                )
            except InterruptedError:
                raise
            except Exception as e:
                raise ValueError(
                    f"Chapter {line['number']}, line {line['idx']} ({line['speaker']}) · {str(e)[:400]}"
                ) from e
            job.check()
            cps = len(text) / seconds
            issue = (
                "Check unusually long or short audio"
                if len(text) > 24 and (cps < 4 or cps > 33)
                else ""
            )
            fields = dict(audio=name, seconds=seconds, take=take, issue=issue)
            change(con, "lines", line["id"], fields)
            if i % 50 == 0 or i == len(todo) - 1:
                touch(con, project["id"])
            con.commit()
            line.update(fields)
            job.completed(seconds)
    result = dict(
        message=f"Recorded {len(todo):,} line{'s' if len(todo) != 1 else ''}."
        if todo
        else "All selected lines are already recorded."
    )
    if len(spoken) == 1:
        result["audio"] = spoken[0]["audio"]
    return result


def loudness(path: Path) -> float | None:
    """Measure integrated loudness so a blind comparison can attenuate the louder player."""
    try:
        result = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-i",
                str(path),
                "-af",
                "ebur128=framelog=verbose",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            timeout=15,
            creationflags=providers.HIDDEN,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    level = re.search(rb"\bI:\s+(-?\d+(?:\.\d+)?) LUFS", result.stderr)
    if not result.returncode and level and float(level[1]) > -70:
        return float(level[1])
    return None


def preview(
    project,
    voice,
    text,
    confirmed,
    speaker="",
    line="",
    sample=None,
    rate=None,
    direction=None,
    fresh=False,
    audition=False,
    *,
    check=None,
):
    entries = [sample] if sample else project.get("words", [])
    spoken, ipa = Lexicon(entries).apply(
        dict(text=text, speaker=speaker, id=line), voice.startswith("mesmer:")
    )
    actor = next((a for a in project.get("actors", []) if a["name"] == speaker), {})
    name, _ = speak(
        voice,
        spoken,
        direction if direction is not None else actor.get("direction", ""),
        project.get("language", "English"),
        rate or actor.get("rate", 1),
        42,
        ipa,
        confirmed,
        fresh=fresh,
        check=check,
    )
    result = dict(audio=name, message="Voice preview ready.")
    if audition:
        result["loudness"] = loudness(MEDIA / name)
    return result
