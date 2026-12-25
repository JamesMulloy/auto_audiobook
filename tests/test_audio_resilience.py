"""Synthetic WAVs and isolated SQLite books. No speech engine or provider runs."""

import shutil
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest
import soundfile as sf

from studio import audio, db, engines, providers, work


def tone(path, frames=4800, rate=24000, channels=1, subtype="PCM_16"):
    samples = np.zeros((frames, channels), dtype=np.int16)
    samples[frames // 2 :] = 2000
    sf.write(path, samples, rate, subtype=subtype)


@pytest.fixture
def synth(backend, monkeypatch):
    def record(voice, text, path, **kwargs):
        tone(path)

    mock = Mock(side_effect=record)
    monkeypatch.setattr(engines, "synthesize", mock)
    monkeypatch.setattr(providers, "speak", Mock(side_effect=AssertionError("unexpected send")))
    return mock


def book(*texts):
    segments = [dict(text=text, speaker="Narrator") for text in texts]
    key = db.save_book(dict(chapters=[dict(title="Test", source="", segments=segments)]))
    return db.project(key)


def lines(project):
    with db.db() as con:
        return db.select_lines(con, project["id"], limit=-1)["items"]


def job():
    task = work.Job()
    task.data.update(seconds=0, done=0)
    return task


@pytest.mark.parametrize(
    "damage", ["empty", "junk", "truncated", "silence", "rate", "stereo", "short", "depth"]
)
def test_corrupt_cache_is_preserved_and_recovery_is_reusable(synth, damage):
    args = ({}, "mesmer:edwin", "Hello.", [])
    original = audio.preview(*args)
    path = audio.MEDIA / original["audio"]
    if damage == "empty":
        path.write_bytes(b"")
    elif damage == "junk":
        path.write_bytes(b"RIFF" + bytes(40))
    elif damage == "truncated":
        path.write_bytes(path.read_bytes()[:-2])
    elif damage == "silence":
        sf.write(path, np.zeros(4800), 24000)
    elif damage == "rate":
        tone(path, rate=16000)
    elif damage == "stereo":
        tone(path, channels=2)
    elif damage == "short":
        tone(path, frames=1199)
    else:
        tone(path, subtype="PCM_24")
    damaged = path.read_bytes()
    replacement = audio.preview(*args)
    assert replacement != original
    assert audio.take_duration(replacement["audio"]) == 0.2
    assert audio.preview(*args) == replacement
    assert synth.call_count == 2
    assert path.read_bytes() == damaged


def test_resume_after_interruption_checks_shared_takes_once(synth, monkeypatch):
    project = book("Same.", "Same.", "Last.")
    task = job()
    task.completed = lambda seconds: task.stop.set()
    with pytest.raises(InterruptedError):
        audio.render(project, lines(project), [], task)
    first, second, last = lines(project)
    assert first["audio"] and not second["audio"] and not last["audio"]
    audio.render(project, lines(project), [], job())
    saved = lines(project)
    assert saved[0]["audio"] == saved[1]["audio"] == first["audio"]
    assert synth.call_count == 2
    check = Mock(wraps=audio.take_duration)
    monkeypatch.setattr(audio, "take_duration", check)
    audio.render(project, saved, [], job())
    assert check.call_count == 2
    assert synth.call_count == 2


def test_repair_never_overwrites_shared_locked_take(synth):
    project = book("Same.", "Same.")
    audio.render(project, lines(project), [], job())
    with db.db() as con:
        con.execute("UPDATE lines SET locked=1 WHERE idx=2")
    first, locked = lines(project)
    path = audio.MEDIA / locked["audio"]
    path.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="line 2 is locked"):
        audio.render(project, [first, locked], [], job())
    assert synth.call_count == 1
    audio.render(project, [first], [], job())
    repaired, unchanged = lines(project)
    assert unchanged == locked
    assert path.read_bytes() == b"damaged"
    assert repaired["audio"] != locked["audio"]
    assert repaired["seconds"] == audio.take_duration(repaired["audio"]) == 0.2


def test_corrupt_external_take_requires_confirmation_before_any_render(synth, monkeypatch):
    project = book("Local.", "Private.")
    first, second = lines(project)
    project["actors"].append(dict(name="Guest", voice="external:reader:voice"))
    second.update(speaker="Guest", audio="unusable.wav")
    (audio.MEDIA / second["audio"]).write_bytes(b"bad")
    lookup = Mock(side_effect=AssertionError("unexpected lookup"))
    monkeypatch.setattr(providers, "lookup", lookup)
    with pytest.raises(ValueError, match="Confirm"):
        audio.render(project, [first, second], [], job())
    synth.assert_not_called()
    lookup.assert_not_called()
    providers.speak.assert_not_called()


def test_interrupted_repair_does_not_publish_or_change_line(synth):
    project = book("Interrupted.")
    audio.render(project, lines(project), [], job())
    original = lines(project)
    path = audio.MEDIA / original[0]["audio"]
    path.write_bytes(b"bad")
    synth.side_effect = InterruptedError()
    with pytest.raises(InterruptedError):
        audio.render(project, lines(project), [], job())
    assert lines(project) == original
    assert list(audio.MEDIA.iterdir()) == [path]
    assert path.read_bytes() == b"bad"


def test_lost_retake_does_not_revert_to_rejected_original(synth):
    project = book("Try again.")
    original = audio.render(project, lines(project), [], job())["audio"]
    retake = audio.render(project, lines(project), [], job(), retake=True)["audio"]
    assert retake != original
    (audio.MEDIA / retake).write_bytes(b"bad")
    repaired = audio.render(project, lines(project), [], job())["audio"]
    assert repaired not in {original, retake}
    assert lines(project)[0]["take"] == 1
    assert synth.call_count == 3
    assert audio.take_duration(original) == audio.take_duration(repaired) == 0.2


def test_long_take_is_not_silently_cut_off(tmp_path):
    source = tmp_path / "source.wav"
    target = tmp_path / "take.wav"
    tone(source, frames=300 * 24000 + 1)
    with pytest.raises(ValueError, match="Split the line"):
        audio.finish(source, target)
    assert not target.exists()


def test_silent_provider_piece_stops_before_more_text_is_sent(split_voice):
    def respond(connection, voice, text, instructions, language, path):
        if text == "Next.":
            sf.write(path, np.zeros(4800), 24000)
        else:
            tone(path)

    providers.speak.side_effect = respond
    with pytest.raises(ValueError, match="silence"):
        audio.preview({}, split_voice, "First. Next. Last.", ["reader"])
    assert [call.args[2] for call in providers.speak.call_args_list] == ["First.", "Next."]
    assert not list(audio.MEDIA.iterdir())


def test_fades_cannot_leave_a_silent_take(tmp_path):
    source = tmp_path / "source.wav"
    samples = np.zeros(4800)
    samples[0] = 0.5
    sf.write(source, samples, 24000)
    target = tmp_path / "take.wav"
    with pytest.raises(ValueError, match="silence"):
        audio.finish(source, target)
    assert not target.exists()


def test_cancelled_preflight_does_not_scan_or_record(synth, monkeypatch):
    project = book("Ready.")
    audio.render(project, lines(project), [], job())
    check = Mock(wraps=audio.take_duration)
    monkeypatch.setattr(audio, "take_duration", check)
    task = job()
    task.stop.set()
    with pytest.raises(InterruptedError):
        audio.render(project, lines(project), [], task)
    check.assert_not_called()
    assert synth.call_count == 1


def truncated_tone(path, rate=24000):
    tone(path, frames=48000, rate=rate)
    # Leave 12,000 audible frames so silence and minimum-length checks would pass.
    payload = path.read_bytes()
    path.write_bytes(payload[:44] + payload[-24000:])


@pytest.mark.parametrize("rate", [24000, 48000])
def test_declared_wav_length_is_checked_before_normalization(tmp_path, rate):
    source = tmp_path / "source.wav"
    truncated_tone(source, rate)
    target = tmp_path / "take.wav"
    with pytest.raises(ValueError, match="truncated"):
        audio.finish(source, target)
    assert not target.exists()


def test_converted_speech_requires_strict_decode(tmp_path, monkeypatch):
    run = Mock(return_value=SimpleNamespace(returncode=1))
    monkeypatch.setattr(audio.subprocess, "run", run)
    with pytest.raises(ValueError, match="decode"):
        audio.convert(tmp_path / "part.wav", tmp_path / "decoded.wav")
    args = run.call_args.args[0]
    assert args.index("-xerror") < args.index("-i")
    assert args[args.index("-err_detect") + 1] == "explode"


@pytest.mark.parametrize("format", ["FLAC", "WAV"])
def test_other_supported_encodings_still_normalize(tmp_path, format):
    source = tmp_path / "raw.wav"
    sf.write(
        source,
        np.full(4800, 0.1),
        24000,
        format=format,
        subtype="FLOAT" if format == "WAV" else "PCM_24",
    )
    assert audio.finish(source, tmp_path / "take.wav") == 0.2


@pytest.fixture
def split_voice(synth, monkeypatch):
    connection = SimpleNamespace(kind="speech", speech=SimpleNamespace(maxCharacters=6))
    monkeypatch.setattr(providers, "lookup", lambda pid: connection)
    monkeypatch.setattr(providers, "fingerprint", lambda connection: "test")
    monkeypatch.setattr(audio, "convert", shutil.copyfile)
    return "external:reader:voice"


def test_truncated_piece_stops_before_next_request(split_voice):
    providers.speak.side_effect = lambda *args: truncated_tone(args[-1])
    with pytest.raises(ValueError, match="truncated"):
        audio.preview({}, split_voice, "First. Next.", ["reader"])
    providers.speak.assert_called_once()
    assert not list(audio.MEDIA.iterdir())


@pytest.mark.parametrize("preview", [False, True])
def test_stop_during_split_request_sends_no_more_text(split_voice, preview):
    task = job()
    text = "First. Next. Last."
    project = book(text)
    project["actors"][0]["voice"] = split_voice
    original = lines(project)

    def respond(*args):
        tone(args[-1])
        task.stop.set()

    providers.speak.side_effect = respond
    with pytest.raises(InterruptedError):
        if preview:
            audio.preview({}, split_voice, text, ["reader"], check=task.check)
        else:
            audio.render(project, lines(project), ["reader"], task)
    assert [call.args[2] for call in providers.speak.call_args_list] == ["First."]
    assert not list(audio.MEDIA.iterdir())
    assert lines(project) == original


def test_stop_during_piece_conversion_prevents_next_request(split_voice, monkeypatch):
    task = job()
    providers.speak.side_effect = lambda *args: tone(args[-1])

    def convert(source, dest):
        shutil.copyfile(source, dest)
        task.stop.set()

    monkeypatch.setattr(audio, "convert", convert)
    with pytest.raises(InterruptedError):
        audio.preview({}, split_voice, "First. Next.", ["reader"], check=task.check)
    providers.speak.assert_called_once()
    assert not list(audio.MEDIA.iterdir())


def test_stop_during_normalization_does_not_publish(synth, monkeypatch):
    task = job()
    finish = audio.finish

    def stop_after_finish(*args):
        duration = finish(*args)
        task.stop.set()
        return duration

    monkeypatch.setattr(audio, "finish", stop_after_finish)
    project = book("Ready.")
    original = lines(project)
    with pytest.raises(InterruptedError):
        audio.render(project, lines(project), [], task)
    assert lines(project) == original
    assert not list(audio.MEDIA.iterdir())


def test_regeneration_invalidates_shared_audits_but_cache_hits_keep_them(synth, monkeypatch):
    project = book("Same.", "Same.", "Other.")
    audio.render(project, lines(project), [], job())
    saved = lines(project)
    review = Mock(return_value="")
    monkeypatch.setattr(engines, "audit", review)
    work.audit(saved, job())
    assert review.call_count == 3
    name = saved[0]["audio"]
    assert name == saved[1]["audio"] != saved[2]["audio"]
    uncached_line = dict(saved[0], audio="")
    assert audio.render(project, [uncached_line], [], job())["audio"] == name
    work.audit(saved, job())
    assert review.call_count == 3
    (audio.MEDIA / name).unlink()
    audio.render(project, lines(project), [], job())
    assert [line["audio"] for line in lines(project)] == [name, name, saved[2]["audio"]]
    assert synth.call_count == 3
    review.reset_mock()
    work.audit(lines(project), job())
    assert [call.args[0] for call in review.call_args_list] == ["Same.", "Same."]
