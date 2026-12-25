import pytest
from pydantic import ValidationError

from studio import db
from studio.attribution import Attribution, assign_speakers


@pytest.fixture()
def library(tmp_path, monkeypatch):
    for name in ("ROOT", "MEDIA", "ORIGINALS", "EXPORTS"):
        monkeypatch.setattr(db, name, tmp_path / name)
    db.init()
    with db.db() as con:
        for book in ("book", "other"):
            db.add(con, "books", dict(id=book, updated=1))
            db.add(con, "chapters", dict(id=book, book=book))
            for name in ("Unknown", "Narrator", "Mary" if book == "book" else "Paul"):
                aliases = "M, Miss Grey" if name == "Mary" else ""
                db.add(con, "actors", dict(id=db.uid(), book=book, name=name, aliases=aliases))
        for line in ("a", "b", "other"):
            db.add(
                con,
                "lines",
                dict(
                    id=line,
                    chapter="other" if line == "other" else "book",
                    text="Hello!",
                    original="Hello.",
                    kind="dialogue",
                    speaker="Unknown",
                    audio=line + ".wav",
                    seconds=2,
                    take=3,
                    review="Identify speaker",
                    issue="Check audio",
                    confidence=0.2,
                ),
            )


def correction(line, speaker="Mary", expected="Unknown"):
    return Attribution(line=line, speaker=speaker, expected_speaker=expected)


def snapshot():
    with db.db() as con:
        return {
            table: db.rows(con, f"SELECT * FROM {table} ORDER BY id")
            for table in ("books", "actors", "lines")
        }


def test_assign_alias_and_narrator(library):
    before = snapshot()
    assert assign_speakers("book", [correction("a", " miss GREY "), correction("b", "narrator")]) == {
        "changes": 2
    }
    after = snapshot()
    for line, speaker in zip(before["lines"][:2], ("Mary", "Narrator"), strict=True):
        line.update(speaker=speaker, manual=1, review="", confidence=1, audio="", seconds=0, issue="")
    assert after["books"][0]["updated"] > 1
    before["books"][0]["updated"] = after["books"][0]["updated"]
    assert after == before


def test_same_speaker_preserves_take_and_review(library):
    with db.db() as con:
        db.change(con, "lines", "a", dict(speaker="Mary"))
    before = snapshot()
    assert assign_speakers("book", [correction("a", "M", "miss grey")]) == {"changes": 0}
    assert snapshot() == before


@pytest.mark.parametrize(
    ("second", "fields"),
    [
        (correction("a"), {}),
        (correction("other"), {}),
        (correction("missing"), {}),
        (correction("b", "Paul"), {}),
        (correction("b", " "), {}),
        (correction("b", expected="Narrator"), {}),
        (correction("b"), dict(manual=1)),
        (correction("b"), dict(locked=1)),
        (correction("b"), dict(kind="silence")),
        (correction("b"), dict(kind="heading")),
    ],
)
def test_invalid_second_change_rolls_back_batch(library, second, fields):
    with db.db() as con:
        db.change(con, "lines", "b", fields)
    before = snapshot()
    with pytest.raises(ValueError):
        assign_speakers("book", [correction("a"), second])
    assert snapshot() == before


def test_ambiguous_alias(library):
    with db.db() as con:
        db.add(con, "actors", dict(id=db.uid(), book="book", name="Max", aliases="m"))
    before = snapshot()
    with pytest.raises(ValueError, match="unique"):
        assign_speakers("book", [correction("a", "M")])
    assert snapshot() == before


def test_batch_limit(library):
    with pytest.raises(ValueError, match="50"):
        assign_speakers("book", [correction(str(i)) for i in range(51)])


def test_requires_expected_speaker_and_forbids_text():
    with pytest.raises(ValidationError):
        Attribution(line="a", speaker="Mary")
    with pytest.raises(ValidationError):
        Attribution(line="a", speaker="Mary", expected_speaker="Unknown", text="Replace prose")
