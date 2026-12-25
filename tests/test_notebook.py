"""Production notes are book-scoped and independent of recorded takes."""

import pytest

from studio import db, editing, notebook
from studio.notebook import delete_note, get_notes, save_note


@pytest.fixture(autouse=True)
def library(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "ROOT", tmp_path)
    for key in ("MEDIA", "ORIGINALS", "EXPORTS"):
        monkeypatch.setattr(db, key, tmp_path / key.lower())
    db.init()
    with db.db() as con:
        con.executemany("INSERT INTO books(id) VALUES(?)", [("a",), ("b",)])
        con.executemany(
            "INSERT INTO actors(id,book,name) VALUES(?,?,?)",
            [("tess", "a", "Tess"), ("nils", "a", "Nils"), ("other", "b", "Tess")],
        )
        con.execute("INSERT INTO chapters(id,book) VALUES('chapter','a')")
        con.execute(
            """INSERT INTO lines(id,chapter,speaker,audio,take,seconds)
               VALUES('line','chapter','Tess','saved.wav',3,2)"""
        )


def test_notes_persist_in_edit_order_without_changing_takes(monkeypatch):
    times = iter([10, 20, 30])
    monkeypatch.setattr(notebook, "time", lambda: next(times))
    first = save_note("a", "Pacing", "Slow", "tess")
    second = save_note("a", "Pacing", "Pause\nhere.")
    assert get_notes("a") == [second, first]
    revised = save_note("a", "Style", "Relaxed", note_id=first["id"])
    assert revised == dict(
        id=first["id"], book="a", title="Style", body="Relaxed", actor="", updated=30
    )
    db.init()
    assert get_notes("a") == [revised, second]
    delete_note("a", second["id"])
    assert get_notes("a") == [revised]
    with db.db() as con:
        assert db.one(con, "SELECT audio,take,seconds FROM lines") == dict(
            audio="saved.wav", take=3, seconds=2
        )


def test_ownership_and_missing_ids():
    note = save_note("a", "Tone", "Warm", "tess")
    assert get_notes("b") == []
    with pytest.raises(ValueError):
        get_notes("missing")
    with pytest.raises(ValueError):
        save_note("missing", "", "Warm")
    with pytest.raises(ValueError):
        save_note("a", "", "Warm", "other")
    with pytest.raises(ValueError):
        save_note("a", "", "Warm", "other", note["id"])
    with pytest.raises(ValueError):
        save_note("b", "", "Warm", note_id=note["id"])
    with pytest.raises(ValueError):
        delete_note("b", note["id"])
    assert get_notes("a") == [note]
    delete_note("a", note["id"])
    with pytest.raises(ValueError):
        save_note("a", "", "Warm", note_id=note["id"])
    assert get_notes("a") == []


def test_merge_and_actor_deletion_preserve_notes_until_book_deletion():
    note = save_note("a", "Tone", "Warm", "tess")
    editing.merge("a", "tess", "nils")
    assert get_notes("a") == [dict(note, actor="nils")]
    with db.db() as con:
        con.execute("DELETE FROM actors WHERE id='nils'")
    assert get_notes("a")[0]["actor"] == ""
    with db.db() as con:
        con.execute("DELETE FROM books WHERE id='a'")
        assert not db.rows(con, "SELECT * FROM notes")


@pytest.mark.parametrize("title,body", [("x" * 121, "ok"), ("", "x" * 4001), ("", ""), ("", " \n")])
def test_invalid_text_leaves_original_unchanged(title, body):
    note = save_note("a", "x" * 120, "y" * 4000)
    with pytest.raises(ValueError):
        save_note("a", title, body, note_id=note["id"])
    assert get_notes("a") == [note]


def test_cap_applies_to_creations_per_book(monkeypatch):
    monkeypatch.setattr(notebook, "MAX_NOTES", 1)
    note = save_note("a", "", "First")
    with pytest.raises(ValueError):
        save_note("a", "", "Second", "tess")
    revised = save_note("a", "", "Revised", note_id=note["id"])
    assert get_notes("a") == [revised]
    save_note("b", "", "Separate")
