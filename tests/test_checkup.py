"""Recording checks use synthetic scripts and local PCM only."""

import wave
from unittest.mock import Mock, call

import pytest

from studio import audio, db
from studio.checkup import check_book


@pytest.fixture
def catalog(backend, monkeypatch):
    voices = Mock(return_value=[dict(id="local", available=True), dict(id="offline", available=False)])
    monkeypatch.setattr(audio, "catalog", voices)
    with db.db() as con:
        db.add(con, "books", dict(id="book"))
        for number, chapter in enumerate(("first", "second"), 1):
            db.add(con, "chapters", dict(id=chapter, book="book", idx=number))
        for speaker, voice in (("Narrator", "local"), ("Unknown", "local"), ("Ada", "offline")):
            db.add(con, "actors", dict(id=speaker, book="book", name=speaker, voice=voice))
    return voices


def script(*lines, chapter="first"):
    with db.db() as con:
        for idx, fields in enumerate(lines, 1):
            defaults = dict(
                id=f"{chapter}-{idx}",
                chapter=chapter,
                idx=idx,
                speaker="Narrator",
                kind="narration",
                text="PRIVATE manuscript",
            )
            db.add(con, "lines", defaults | fields)


def test_shared_takes_and_locked_damage_are_checked_without_changes(catalog, monkeypatch):
    with wave.open(str(db.MEDIA / "good.wav"), "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(b"\x40\x00" * 2400)
    (db.MEDIA / "bad.wav").write_bytes(b"corrupt")
    script(
        dict(audio="good.wav", speaker="Ada", locked=1),
        dict(audio="bad.wav"),
        dict(audio="missing.wav", locked=1),
        dict(),
    )
    script(dict(audio="good.wav"), dict(audio="bad.wav"), chapter="second")
    probe = Mock(wraps=audio.take_duration)
    monkeypatch.setattr(audio, "take_duration", probe)
    with db.db() as con:
        before = list(con.iterdump())
        result = check_book("book")
        assert list(con.iterdump()) == before
    assert (db.MEDIA / "bad.wav").read_bytes() == b"corrupt"
    assert probe.call_args_list == [call("good.wav"), call("bad.wav"), call("missing.wav")]
    catalog.assert_called_once_with()
    issues = result.pop("issues")
    assert result == dict(
        total=6,
        ready=2,
        unrecorded=1,
        damaged=3,
        locked_damaged=1,
        unavailable=0,
        unknown=0,
        review=0,
        blocked=True,
    )
    assert [(i["line"], i["blocking"]) for i in issues] == [
        ("first-3", True),
        ("first-2", False),
        ("second-2", False),
    ]
    assert "Unlock" in issues[0]["reason"]


def test_solo_uses_narrator_only_and_chapter_scope_is_enforced(catalog):
    script(dict(speaker="Ada"), dict(speaker="Unknown"))
    script(dict(kind="silence", speaker="Unknown", audio="obsolete.wav"), chapter="second")
    quiet = check_book("book", "second")
    assert quiet["ready"] == quiet["total"] == 1
    assert quiet["issues"] == []
    catalog.assert_not_called()
    cast = check_book("book", "first")
    assert cast["blocked"] and cast["unavailable"] == cast["unknown"] == 1
    with db.db() as con:
        db.set_preference(con, "solo:book", "1")
    solo = check_book("book")
    assert not solo["blocked"] and solo["unavailable"] == solo["unknown"] == 0
    assert solo["unrecorded"] == 2 and solo["ready"] == 1
    catalog.return_value = []
    assert check_book("book")["unavailable"] == 2
    with db.db() as con:
        db.add(con, "books", dict(id="other"))
    with pytest.raises(ValueError):
        check_book("other", "first")
    with pytest.raises(ValueError):
        check_book("missing")


def test_orphaned_role_and_locked_line_without_a_take(catalog):
    script(dict(speaker="Missing"), dict(locked=1), dict(issue="PRIVATE recording note"))
    report = check_book("book")
    assert report["blocked"] and report["unknown"] == report["unavailable"] == 1
    assert report["damaged"] == report["locked_damaged"] == 1
    assert report["unrecorded"] == 2 and report["review"] == 1
    assert "PRIVATE" not in str(report)


def test_flags_are_private_and_bounded_with_late_blockers_first(catalog):
    script(*[dict(review="PRIVATE review", issue="PRIVATE issue") for _ in range(55)])
    flagged = check_book("book")
    assert not flagged["blocked"] and flagged["review"] == 55
    assert len(flagged["issues"]) == 50
    assert "PRIVATE" not in str(flagged)
    assert "recording" in flagged["issues"][0]["reason"]
    script(dict(speaker="Ada"), chapter="second")
    result = check_book("book")
    assert result["blocked"] and result["total"] == 56 and len(result["issues"]) == 50
    first = result["issues"][0]
    assert first == dict(
        line="second-1",
        chapter="second",
        number=2,
        idx=1,
        speaker="Ada",
        reason="Voice unavailable.",
        blocking=True,
    )
