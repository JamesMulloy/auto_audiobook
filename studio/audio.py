"""Performances and immutable, content-addressed WAV takes."""

import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
from itertools import chain, groupby
from pathlib import Path

import numpy as np
import soundfile as sf

from . import openrouter_speech, providers
from .db import MEDIA, change, db, local_voices, one, touch, uid
from .parsing import split_long
from .pronunciation import Lexicon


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
    args += ["-t", "25" if clip else "300", "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(dest)]
    r = subprocess.run(args, capture_output=True, timeout=90, creationflags=providers.HIDDEN)
    if r.returncode:
        raise ValueError("Couldn’t decode the recording. Check the audio format and voice settings.")


def finish(source, dest, speed=1, clip=False):
    try:
        spec = sf.info(source)
    except sf.LibsndfileError:
        spec = None
    if not spec or spec.samplerate != 24000 or spec.channels != 1 or speed != 1:
        converted = source.parent / "converted.wav"
        convert(source, converted, speed, clip)
        source = converted
    samples, _ = sf.read(source, dtype="float32", frames=(25 if clip else 300) * 24000)
    if (
        len(samples) < (24000 if clip else 1200)
        or not np.isfinite(samples).all()
        or np.max(np.abs(samples)) < 0.001
    ):
        raise ValueError(
            "The voice returned silence or an unusably short clip. Try another voice or longer text."
        )
    # Short fades avoid clicks where the book cuts between speakers.
    fade = np.linspace(0, 1, 120, dtype=np.float32)
    samples[:120] *= fade
    samples[-120:] *= fade[::-1]
    peak = float(np.max(np.abs(samples)))
    rms = float(np.sqrt(np.mean(samples * samples)))
    samples *= min(0.94 / peak, 0.115 / rms, 4.0)
    wav = source.parent / "finished.wav"
    sf.write(wav, samples, 24000, subtype="PCM_16")
    os.replace(wav, dest)
    return len(samples) / 24000


def _connected(connection, voice, text, instructions, language, raw):
    limit = connection.speech.maxCharacters if connection.speech else None
    if not limit or len(text) <= limit:
        providers.speak(connection, voice, text, instructions, language, raw)
        return

    # Some speech models accept less text than one Folio script line.
    part = raw.with_name("part.wav")
    decoded = raw.with_name("decoded.wav")
    with sf.SoundFile(raw, "w", samplerate=24000, channels=1, subtype="PCM_16") as take:
        for piece in split_long(text, limit):
            providers.speak(connection, voice, piece, instructions, language, part)
            convert(part, decoded)
            take.write(sf.read(decoded, dtype="float32")[0])


def speak(voice, text, instructions, language, speed, seed, ipa, confirmed, fresh=False):
    from . import engines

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
    if out.exists():
        return name, sf.info(out).duration
    with tempfile.TemporaryDirectory(dir=MEDIA) as tmp:
        raw = Path(tmp) / "raw.wav"
        if connection:
            _connected(connection, external, text, instructions, language, raw)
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
            engines.synthesize(
                voice, text, raw, instruct=instructions, language=language, seed=seed, **kwargs
            )
        seconds = finish(raw, out, speed)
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
    todo = [
        line for line in spoken if retake or not line["audio"] or not (MEDIA / line["audio"]).is_file()
    ]
    if any(line["locked"] for line in todo):
        raise ValueError("Unlock the selected line before recording a new take.")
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
                    secrets.randbelow(2**31) if retake else 42,
                    ipa,
                    confirmed,
                    fresh=retake,
                )
            except Exception as e:
                raise ValueError(
                    f"Chapter {line['number']}, line {line['idx']} ({line['speaker']}) · {str(e)[:400]}"
                ) from e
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
    )
    result = dict(audio=name, message="Voice preview ready.")
    if audition:
        result["loudness"] = loudness(MEDIA / name)
    return result
