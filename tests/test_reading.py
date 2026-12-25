import pytest

from studio import db
from studio.reading import read_passage


def make_book(*chapters):
    return db.save_book(
        dict(
            chapters=[
                dict(
                    title=f"Part {i}",
                    source="private source",
                    segments=[dict(text=text, speaker="Narrator") for text in chapter],
                )
                for i, chapter in enumerate(chapters, 1)
            ]
        )
    )


def test_current_text_filters_and_privacy(backend):
    book = make_book(["private original", "STRASSE x", "Straße %_", "unrelated"], ["Straße %_"])
    with db.db() as con:
        first, second, third, _, last = db.select_lines(con, book)["items"]
        db.change(con, "lines", first["id"], dict(text="Straße %_", speaker="Éva", review="check"))
        db.change(con, "lines", second["id"], dict(issue="noise", speaker="Éva"))
        db.change(con, "lines", third["id"], dict(speaker="Éva"))
    page = read_passage(book, speaker="ÉVA", query="STRASSE %_", flagged=True)
    assert page["total"] == 1
    (line,) = page["lines"]
    assert line["id"] == first["id"]
    assert line["chapter"] == first["chapter"]
    assert line["speaker"] == "Éva"
    assert line["text"] == "Straße %_"
    assert line["idx"] == line["number"] == 1
    assert "private" not in str(page) and "unrelated" not in str(page)
    assert "original" not in line and "audio" not in line
    assert read_passage(book, query="private")["total"] == 0
    assert read_passage(book, flagged=True)["total"] == 2
    assert read_passage(book, query="strasse %_")["total"] == 3
    assert read_passage(book, chapter=last["chapter"], query="straße")["total"] == 1


def test_overlapping_context_and_match_offsets(backend):
    book = make_book(["outside"], ["a", "hit 1", "b", "hit 2", "c"], ["hit 3"])
    with db.db() as con:
        con.execute("UPDATE lines SET idx=idx*10")
    page = read_passage(book, query="hit", limit=2, context=1)
    assert page["total"] == 3 and page["next_offset"] == 2
    assert [(line["text"], line["match"]) for line in page["lines"]] == [
        ("a", False),
        ("hit 1", True),
        ("b", False),
        ("hit 2", True),
        ("c", False),
    ]
    last = read_passage(book, query="hit", offset=page["next_offset"], context=5)
    assert last["next_offset"] is None
    assert [line["text"] for line in last["lines"]] == ["hit 3"]
    assert read_passage(book, query="hit", offset=3) == dict(total=3, lines=[], next_offset=None)


def test_budget_preserves_complete_matches(backend):
    texts = [str(i).ljust(3000, "x") for i in range(19)]
    book = make_book(texts)
    found = []
    offset = 0
    while offset is not None:
        page = read_passage(book, offset=offset, context=5)
        assert sum(len(line["text"]) for line in page["lines"]) <= 24_000
        found.extend(line["text"] for line in page["lines"] if line["match"])
        offset = page["next_offset"]
        assert offset is None or offset == len(found) > 0
    assert found == texts


def test_oversize_neighbor_cannot_block_a_match(backend):
    book = make_book(["x" * 24_001, "target"])
    page = read_passage(book, query="target", context=1)
    assert [line["text"] for line in page["lines"]] == ["target"]
    with pytest.raises(ValueError, match="24,000"):
        read_passage(book)


def test_caps_and_ownership(backend):
    book = make_book(["a"] * 60 + ["target"] + ["b"] * 60)
    other = make_book(["secret"])
    foreign = read_passage(other)["lines"][0]["chapter"]
    assert read_passage(book, limit=999)["next_offset"] == 100
    assert len(read_passage(book, query="target", context=999)["lines"]) == 11
    with pytest.raises(ValueError):
        read_passage("missing")
    for kwargs in (
        dict(chapter=foreign),
        dict(chapter="missing"),
        dict(offset=-1),
        dict(limit=0),
        dict(context=-1),
        dict(limit=True),
        dict(flagged="false"),
        dict(query=None),
    ):
        with pytest.raises(ValueError):
            read_passage(book, **kwargs)
