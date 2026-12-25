"""Cast transfers across two isolated synthetic books."""

import pytest

from studio import audio, db
from studio.cast_transfer import apply_transfer, plan_transfer


def _book(*names):
    segments = [dict(text="Private manuscript.", speaker=name) for name in names]
    return db.save_book(dict(chapters=[dict(title="One", source="Private source.", segments=segments)]))


@pytest.fixture
def books(tmp_path, monkeypatch):
    for key in ("ROOT", "MEDIA", "ORIGINALS", "EXPORTS"):
        monkeypatch.setattr(db, key, tmp_path / key)
    monkeypatch.setattr(
        audio, "catalog", lambda: [dict(id="new", available=True), dict(id="offline", available=False)]
    )
    db.init()
    source = _book("Narrator", "TESS", "Nils", "Unknown", "Sam", "Lou")
    book = _book("Narrator", "Theresa", "Theresa", "Nils", "Unknown", "Sam", "Lou", "Newcomer")
    with db.db() as con:
        con.execute("UPDATE actors SET voice='new',rate=1.1,direction='Warm' WHERE book=?", (source,))
        con.execute("UPDATE actors SET aliases='T, Tess' WHERE name='Theresa'")
        con.execute("UPDATE actors SET voice='offline' WHERE name='Sam'")
        con.execute("UPDATE actors SET voice='new',rate=1.1,direction='Warm' WHERE name='Lou'")
        con.execute("UPDATE lines SET audio='old.wav',locked=(idx=3) WHERE idx<>4")
    return book, source


def _cast(book):
    return {actor["name"]: actor for actor in db.project(book)["actors"]}


def _takes(book):
    with db.db() as con:
        return [line["audio"] for line in db.select_lines(con, book)["items"]]


def test_preview_and_selective_transfer(books):
    book, source = books
    before = db.project(book)
    original = db.project(source)
    plan = plan_transfer(book, source)
    assert db.project(book) == before
    assert plan["skipped"] == 3
    assert [(r["name"], r["affected"]) for r in plan["roles"]] == [
        ("Narrator", 1),
        ("Nils", 0),
        ("Theresa", 1),
    ]
    assert "Private" not in str(plan)
    role = plan["roles"][2]
    actor = _cast(book)["Theresa"]
    assert role == dict(
        actor=actor["id"],
        source_actor=_cast(source)["TESS"]["id"],
        name="Theresa",
        source_name="TESS",
        voice="new",
        rate=1.1,
        direction="Warm",
        affected=1,
        current={key: actor[key] for key in ("voice", "rate", "direction")},
    )
    assert apply_transfer(book, source, [role["actor"]]) == {"changed": 1}
    assert _cast(book)["Theresa"] == actor | dict(voice="new", rate=1.1, direction="Warm")
    assert _takes(book) == ["old.wav", "", "old.wav", ""] + ["old.wav"] * 4
    assert not db.project(book)["solo"]
    assert db.project(source) == original
    assert all(r["actor"] != role["actor"] for r in plan_transfer(book, source)["roles"])


def test_solo_counts_every_unlocked_take_only_for_narrator(books):
    book, source = books
    with db.db() as con:
        db.set_preference(con, "solo:" + book, "1")
    roles = plan_transfer(book, source)["roles"]
    assert [r["affected"] for r in roles] == [6, 0, 0]
    before = _takes(book)
    assert apply_transfer(book, source, [r["actor"] for r in roles[1:]]) == {"changed": 2}
    assert _takes(book) == before
    apply_transfer(book, source, [roles[0]["actor"]])
    assert _takes(book) == ["", "", "old.wav"] + [""] * 5
    assert db.project(book)["solo"]


def test_aliases_must_be_unique_in_both_directions_and_exact_names_win(books):
    book, source = books

    def names():
        return [r["name"] for r in plan_transfer(book, source)["roles"]]

    with db.db() as con:
        con.execute("UPDATE actors SET aliases='T' WHERE name='TESS'")
        con.execute("UPDATE actors SET aliases='t, Sam' WHERE name='Theresa'")
    assert names() == ["Narrator", "Nils"]
    with db.db() as con:
        con.execute("UPDATE actors SET aliases='t' WHERE name='Theresa'")
    assert names() == ["Narrator", "Nils", "Theresa"]
    with db.db() as con:
        con.execute("UPDATE actors SET aliases='Tess' WHERE name='Newcomer'")
    assert names() == ["Narrator", "Nils"]
    with db.db() as con:
        con.execute("UPDATE actors SET aliases='Tess' WHERE name='Nils' AND book=?", (book,))
    assert names() == ["Narrator", "Nils"]


def test_stale_or_invalid_selection_rejected_before_any_writes(books):
    book, source = books
    narrator, nils, tess = plan_transfer(book, source)["roles"]
    apply_transfer(book, source, [tess["actor"]])
    before = db.project(book)
    takes = _takes(book)
    valid = narrator["actor"]
    for actors in (
        [],
        [valid, valid],
        [valid, "missing"],
        [valid, nils["source_actor"]],
        [valid, tess["actor"]],
    ):
        with pytest.raises(ValueError):
            apply_transfer(book, source, actors)
        assert db.project(book) == before
        assert _takes(book) == takes


def test_cannot_copy_from_same_missing_or_archived_book(books):
    book, source = books
    actor = _cast(book)["Narrator"]["id"]
    with db.db() as con:
        con.execute("UPDATE books SET archived=1 WHERE id=?", (source,))
    for invalid in (book, "missing", source):
        with pytest.raises(ValueError):
            plan_transfer(book, invalid)
        with pytest.raises(ValueError):
            apply_transfer(book, invalid, [actor])
