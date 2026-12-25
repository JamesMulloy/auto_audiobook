"""Scene selection and mixing in an isolated library with synthetic PCM."""

import re
import wave
from copy import deepcopy

import pytest

from studio import db, scenes


@pytest.fixture
def script(backend):
    segments = [
        dict(text="Opening"),
        dict(text="Ready?", speaker="Alice"),
        dict(text="", kind="silence"),
        dict(text="Yes.", speaker="Bob"),
    ]
    book = db.save_book(
        dict(chapters=[dict(title=title, source="", segments=segments) for title in ("One", "Two")])
    )
    with db.db() as con:
        return book, db.select_lines(con, book)["items"]


def test_selection_matches_render_rows_without_changes(script):
    book, rows = script
    selected = scenes.select_scene(book, rows[1]["id"], 3)
    assert selected == rows[1:4]
    with db.db() as con:
        assert db.select_lines(con, book)["items"] == rows


@pytest.mark.parametrize("count", [0, -1, 13, True, 1.5, "2"])
def test_bad_count(script, count):
    book, rows = script
    with pytest.raises(ValueError, match="1 and 12"):
        scenes.select_scene(book, rows[0]["id"], count)


def test_selection_bounds(script):
    book, rows = script
    with pytest.raises(ValueError, match="this book"):
        scenes.select_scene("other", rows[1]["id"], 2)
    with pytest.raises(ValueError, match="chapter"):
        scenes.select_scene(book, rows[3]["id"], 2)
    with pytest.raises(ValueError, match="spoken"):
        scenes.select_scene(book, rows[2]["id"], 1)
    with db.db() as con:
        db.change(con, "lines", rows[1]["id"], dict(text="a" * 3000))
        db.change(con, "lines", rows[2]["id"], dict(text="silent"))
    assert len(scenes.select_scene(book, rows[1]["id"], 2)) == 2
    with pytest.raises(ValueError, match="3,000"):
        scenes.select_scene(book, rows[1]["id"], 3)


def tone(name, sample, frames, rate=24000):
    pcm = sample.to_bytes(2, "little", signed=True) * frames
    with wave.open(str(db.MEDIA / name), "wb") as wav:
        wav.setparams((1, 2, rate, frames, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return pcm


@pytest.fixture
def cast(backend):
    first = tone("first.wav", 300, 1201)
    second = tone("second.wav", -400, 2407)
    lines = [
        dict(kind="dialogue", audio="first.wav", before=1, pause=2),
        dict(kind="silence", audio="ignored.wav", before=3, pause=4),
        dict(kind="dialogue", audio="second.wav", before=5, pause=6),
    ]
    return lines, bytes(48) + first + bytes(14 * 48) + second + bytes(6 * 48)


def test_exact_pcm_and_cache(cast, monkeypatch):
    lines, expected = cast
    original = deepcopy(lines)
    takes = {path: path.read_bytes() for path in db.MEDIA.iterdir()}
    result = scenes.mix_scene(lines, lambda: None)
    assert lines == original
    assert re.fullmatch(r"[0-9a-f]{64}\.wav", result["audio"])
    assert result["seconds"] == len(expected) / 48000
    with wave.open(str(db.MEDIA / result["audio"]), "rb") as wav:
        assert wav.getparams()[:4] == (1, 2, 24000, len(expected) // 2)
        assert wav.readframes(wav.getnframes()) == expected
    assert all(path.read_bytes() == data for path, data in takes.items())
    monkeypatch.setattr(scenes.tempfile, "TemporaryDirectory", lambda **kw: pytest.fail("cache miss"))
    assert scenes.mix_scene(lines, lambda: None) == result


def test_damage_and_same_length_regeneration(cast):
    lines, expected = cast
    result = scenes.mix_scene(lines, lambda: None)
    path = db.MEDIA / result["audio"]
    original = path.read_bytes()
    for damaged in (original[:-2], original[:-2] + b"xx"):
        path.write_bytes(damaged)
        assert scenes.mix_scene(lines, lambda: None) == result
        assert path.read_bytes() == original
    tone("first.wav", 700, 1201)
    changed = scenes.mix_scene(lines, lambda: None)
    assert changed["audio"] != result["audio"]
    assert changed["seconds"] == result["seconds"]
    assert path.read_bytes() == original
    lines[1]["pause"] += 1
    assert scenes.mix_scene(lines, lambda: None)["seconds"] == (len(expected) + 48) / 48000


@pytest.mark.parametrize("damage", ["missing", "partial", "rate", "silent"])
def test_bad_take_even_with_cached_mix(cast, damage):
    lines, _ = cast
    scenes.mix_scene(lines, lambda: None)
    path = db.MEDIA / "second.wav"
    if damage == "missing":
        path.unlink()
    elif damage == "partial":
        path.write_bytes(path.read_bytes()[:-2])
    elif damage == "rate":
        tone(path.name, 400, 2407, 16000)
    else:
        tone(path.name, 0, 2407)
    before = set(db.MEDIA.iterdir())
    with pytest.raises(ValueError, match="valid audio"):
        scenes.mix_scene(lines, lambda: None)
    assert set(db.MEDIA.iterdir()) == before


def test_duration_limit(cast):
    lines, _ = cast
    lines[1]["pause"] = 300000
    with pytest.raises(ValueError, match="five minutes"):
        scenes.mix_scene(lines, lambda: None)


def test_cancellation_before_publish_cleans_staging(cast):
    lines, _ = cast
    takes = {path: path.read_bytes() for path in db.MEDIA.iterdir()}

    def check():
        if any(path.stat().st_size for path in db.MEDIA.glob("*/*.wav")):
            raise InterruptedError

    with pytest.raises(InterruptedError):
        scenes.mix_scene(lines, check)
    assert {path: path.read_bytes() for path in db.MEDIA.iterdir()} == takes


def test_take_changed_between_passes_is_never_published(cast, monkeypatch):
    lines, _ = cast
    original = scenes._cached

    def regenerate(path, frames, check):
        tone("second.wav", 800, 2407)
        return original(path, frames, check)

    monkeypatch.setattr(scenes, "_cached", regenerate)
    with pytest.raises(ValueError, match="changed"):
        scenes.mix_scene(lines, lambda: None)
    assert {path.name for path in db.MEDIA.iterdir()} == {"first.wav", "second.wav"}
