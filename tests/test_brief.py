import pytest

from studio import db
from studio.brief import casting_brief

pytestmark = pytest.mark.usefixtures("backend")


def _book(*chapters):
    return db.save_book(
        dict(chapters=[dict(title="Test", source="", segments=lines) for lines in chapters])
    )


def _line(speaker, text, kind="dialogue", **fields):
    return dict(speaker=speaker, text=text, kind=kind, **fields)


def test_brief_ranks_only_this_books_named_dialogue_and_uses_current_text():
    _book([_line("Mia", "Other book")])
    book = _book(
        [_line("Mia", "Draft"), _line("Sam", "A much longer single line than Mia's.")],
        [
            _line("Narrator", "Attribution"),
            _line("Unknown", "Unresolved"),
            _line("Sam", "An aside", "thought"),
            _line("Sam", "Background", "narration"),
            _line("Lee", "  \t"),
            _line("Lee", "Break", "silence"),
        ],
        [_line("MIA", "Wait!", emotion="urgent", delivery="shout")],
    )
    with db.db() as con:
        con.execute("UPDATE lines SET text='Listen.' WHERE text='Draft'")
        mia = db.one(con, "SELECT * FROM actors WHERE book=? AND name='Mia'", book)
        before = list(con.iterdump())
    result = casting_brief(book)
    assert result == casting_brief(book)
    assert result["unknown_dialogue_lines"] == 1
    assert result["total"] == 2 and result["next_offset"] is None
    lead, other = result["roles"]
    assert lead["actor_id"] == mia["id"] and lead["voice"] == mia["voice"]
    assert lead["name"] == "Mia" and lead["rank"] == 1
    assert lead["dialogue_lines"] == 2 and lead["dialogue_chars"] == 12
    assert (lead["first_chapter"], lead["last_chapter"], lead["chapters"]) == (1, 3, 2)
    assert other["name"] == "Sam" and other["dialogue_lines"] == 1
    assert {p["text"] for p in lead["passages"]} == {"Listen.", "Wait!"}
    with db.db() as con:
        assert before == list(con.iterdump())
        for role in result["roles"]:
            for sample in role["passages"]:
                row = db.one(
                    con,
                    """SELECT l.speaker,l.text,c.book,c.id,c.idx FROM lines l
                       JOIN chapters c ON c.id=l.chapter WHERE l.id=?""",
                    sample["line_id"],
                )
                assert row == dict(
                    speaker=role["name"],
                    text=sample["text"],
                    book=book,
                    id=sample["chapter_id"],
                    idx=sample["chapter"],
                )


def test_prefers_distinct_clear_contrasting_readings_and_bounds_long_speech():
    plain = "We can catch the last train if we leave before the fog gets any thicker."
    quiet = "They might still be listening."
    long = "I remember that day. " * 100
    book = _book(
        [
            _line("Jo", plain),
            _line("Jo", plain),
            _line("Jo", plain + " Hurry."),
            _line("Jo", long, review="Verify speaker"),
        ],
        [_line("Jo", quiet, delivery="whisper"), _line("Ben", long, review="Check")],
    )
    jo, ben = casting_brief(book)["roles"]
    assert jo["review_lines"] == 1
    assert "contrasting" in jo["why"] and "flagged" in ben["why"]
    assert [p["delivery"] for p in jo["passages"]] == ["natural", "whisper"]
    assert jo["passages"][1]["text"] == quiet
    (sample,) = ben["passages"]
    assert sample["truncated"] and sample["needs_review"]
    assert 0 < len(sample["text"]) <= 180 and long.startswith(sample["text"])


def test_stable_paging_ties_and_duplicate_passages():
    names = [f"Role {i:02}" for i in range(14)]
    book = _book([_line(name, "Again.") for name in reversed(names)] * 2)
    roles = []
    for offset in (0, 6, 12):
        page = casting_brief(book, offset)
        assert page["total"] == len(names)
        assert page["next_offset"] == (offset + 6 if offset < 12 else None)
        roles.extend(page["roles"])
    assert [r["name"] for r in roles] == names
    assert [r["rank"] for r in roles] == list(range(1, 15))
    assert all(len(r["passages"]) == 1 for r in roles)
    assert casting_brief(book, 100)["roles"] == []


def test_longer_dialogue_wins_ties_and_chapter_variety_breaks_sample_ties():
    book = _book(
        [_line("A", "Yes.")] * 3
        + [_line("B", "We are running out of time."), _line("B", "We are running out of fuel.")],
        [_line("B", "We are running out of food.")],
    )
    lead, other = casting_brief(book)["roles"]
    assert (lead["name"], other["name"]) == ("B", "A")
    assert [p["chapter"] for p in lead["passages"]] == [1, 2]
    assert "2 chapters" in lead["why"]


def test_no_dialogue_missing_book_and_invalid_offset():
    book = _book([_line("Narrator", "A quiet day.", "narration")])
    result = casting_brief(book)
    assert result["roles"] == [] and result["next_offset"] is None
    with pytest.raises(ValueError):
        casting_brief(db.uid())
    with pytest.raises(ValueError):
        casting_brief(book, -1)
