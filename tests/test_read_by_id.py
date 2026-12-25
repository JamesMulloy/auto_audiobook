import pytest

from studio import db
from studio.reading import read_passage


@pytest.fixture
def script(backend):
    book = db.save_book(
        dict(
            chapters=[
                dict(
                    title="One",
                    source="",
                    segments=[dict(text=t, speaker="Narrator") for t in ("Before", "Here", "After")],
                ),
                dict(title="Two", source="", segments=[dict(text="Here", speaker="Narrator")]),
            ]
        )
    )
    with db.db() as con:
        rows = db.select_lines(con, book)["items"]
    return book, rows


def test_exact_line_with_chapter_context(script):
    book, rows = script
    target = rows[1]["id"]
    with db.db() as con:
        db.change(con, "lines", target, dict(issue="noise", speaker="Ada"))
    page = read_passage(book, line=target, context=5, speaker="ada", query="HERE", flagged=True)
    assert page["total"] == 1 and page["next_offset"] is None
    assert [(item["id"], item["match"]) for item in page["lines"]] == [
        (rows[0]["id"], False),
        (target, True),
        (rows[2]["id"], False),
    ]


def test_line_intersects_filters(script):
    book, rows = script
    target = rows[1]["id"]
    for filters in (
        dict(chapter=rows[-1]["chapter"]),
        dict(speaker="Ada"),
        dict(query="After"),
        dict(flagged=True),
    ):
        assert read_passage(book, line=target, context=1, **filters) == dict(
            total=0, lines=[], next_offset=None
        )


def test_foreign_and_stale_line(script):
    book, rows = script
    other = db.save_book(
        dict(chapters=[dict(title="Other", source="", segments=[dict(text="Here", speaker="Ada")])])
    )
    target = rows[1]["id"]
    with pytest.raises(ValueError, match="no longer"):
        read_passage(other, line=target, context=1)
    with db.db() as con:
        con.execute("DELETE FROM lines WHERE id=?", (target,))
    with pytest.raises(ValueError, match="no longer"):
        read_passage(book, line=target)
    with pytest.raises(ValueError, match="strings"):
        read_passage(book, line=None)


def test_paging_with_and_without_line(script):
    book, rows = script
    first = read_passage(book, query="Here", limit=1)
    assert first["total"] == 2 and first["next_offset"] == 1
    last = read_passage(book, query="Here", offset=first["next_offset"], line="")
    assert [item["id"] for item in last["lines"]] == [rows[-1]["id"]]
    assert read_passage(book, line=rows[1]["id"], offset=1) == dict(total=1, lines=[], next_offset=None)
