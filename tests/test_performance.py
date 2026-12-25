"""A conversational casting request changes the entire performance or nothing."""

import pytest

from studio import db, engines, providers
from studio.editing import Part, performance


@pytest.fixture
def book(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "ROOT", tmp_path)
    for key in ("MEDIA", "ORIGINALS", "EXPORTS"):
        monkeypatch.setattr(db, key, tmp_path / key.lower())
    monkeypatch.setattr(
        engines,
        "catalog",
        lambda: [
            dict(id="mesmer:maeve", available=True),
            dict(id="mesmer:hugh", available=False),
        ],
    )
    db.init()
    chapter = dict(
        title="Harbor",
        source="",
        segments=[dict(text="Hello.", speaker=name) for name in ("Narrator", "Tess", "Nils", "Tess")],
    )
    book = db.save_book({"chapters": [chapter]})
    with db.db() as con:
        con.execute("UPDATE actors SET aliases='Theresa' WHERE name='Tess'")
        con.execute("UPDATE lines SET audio='old.wav', seconds=2, locked=(idx=4)")
    return book


def takes(book):
    with db.db() as con:
        return [line["audio"] for line in db.select_lines(con, book)["items"]]


def test_cast_and_solo_compare_effective_settings_in_both_directions(book):
    # The new narrator sounds exactly like the old Tess, even as we change her future part.
    performance(
        book, [Part(speaker="Narrator", voice="mesmer:maeve"), Part(speaker=" tess ", rate=1.1)], True
    )
    assert takes(book) == ["", "old.wav", "", "old.wav"]
    assert db.project(book)["solo"]
    tess = next(a for a in db.project(book)["actors"] if a["name"] == "Tess")
    assert (tess["voice"], tess["aliases"], tess["rate"]) == ("mesmer:maeve", "Theresa", 1.1)
    with db.db() as con:
        con.execute("UPDATE lines SET audio='solo.wav' WHERE audio=''")
    performance(book, [Part(speaker="Nils", direction="Calm")])
    assert takes(book) == ["solo.wav", "old.wav", "solo.wav", "old.wav"]
    performance(book, [Part(speaker="Tess", rate=1), Part(speaker="Narrator", rate=1.2)], False)
    assert not db.project(book)["solo"]
    assert takes(book) == ["", "old.wav", "", "old.wav"]


def test_connected_voice_is_saved_without_contacting_provider(book, monkeypatch):
    monkeypatch.setattr(providers, "request", lambda *args: pytest.fail("unexpected request"))
    provider = providers.Connection(
        name="Example",
        kind="speech",
        adapter="openai",
        endpoint="https://example.org",
        model="reader",
        voices="Ada",
    )
    voice = f"external:{providers.save(provider)}:Ada"
    performance(book, [Part(speaker="Tess", voice=voice, direction="Soft")])
    assert takes(book) == ["old.wav", "", "old.wav", "old.wav"]
    performance(book, [Part(speaker="Tess", direction="")])
    tess = next(a for a in db.project(book)["actors"] if a["name"] == "Tess")
    assert (tess["voice"], tess["direction"]) == (voice, "")
    performance(book, [], solo=True)
    performance(book, [Part(speaker="Narrator", rate=0.9)])
    assert takes(book) == ["", "", "", "old.wav"]


@pytest.mark.parametrize(
    "part",
    [
        Part(speaker="Missing", rate=1),
        Part(speaker="Nils", voice="mesmer:hugh"),
        Part(speaker="Nils", voice="external:missing:Ada"),
        Part(speaker="TESS", direction="Soft"),
        Part(speaker="Nils"),
    ],
)
def test_invalid_part_leaves_entire_book_unchanged(book, part):
    before = db.project(book)
    with pytest.raises(ValueError):
        performance(book, [Part(speaker="Tess", rate=1.2), part], solo=True)
    assert db.project(book) == before
    assert takes(book) == ["old.wav"] * 4


def test_empty_request_and_unrecognized_fields_are_rejected(book):
    with pytest.raises(ValueError):
        performance(book, [])
    with pytest.raises(ValueError):
        Part(speaker="Tess", aliases="T", rate=1)


def test_explicit_new_role_preserves_existing_performances(book):
    performance(book, [Part(speaker="Dockhand", voice="mesmer:maeve", create=True, rate=0.96)])
    role = next(a for a in db.project(book)["actors"] if a["name"] == "Dockhand")
    assert role["voice"] == "mesmer:maeve" and role["rate"] == 0.96 and role["n"] == 0
    assert takes(book) == ["old.wav"] * 4


@pytest.mark.parametrize("name", ["tess", "THERESA", "Narrator", "Unknown", "  "])
def test_ambiguous_or_reserved_names_block_all_new_roles(book, name):
    before = db.project(book)
    with pytest.raises(ValueError):
        performance(
            book,
            [
                Part(speaker="Dockhand", voice="mesmer:maeve", create=True),
                Part(speaker=name, voice="mesmer:maeve", create=True),
            ],
        )
    assert db.project(book) == before
