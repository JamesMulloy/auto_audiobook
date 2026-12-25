import pytest

from studio import db, editing
from studio.term_finder import find_terms


def make_book(*texts):
    return db.save_book(
        dict(
            chapters=[
                dict(
                    title="HiddenTitle",
                    source="HiddenSource HiddenSource",
                    segments=[dict(text=text, speaker="Narrator")],
                )
                for text in texts
            ]
        )
    )


def test_names_places_acronyms_and_labels(backend):
    book = make_book(
        "CHAPTER IV",
        "Chapter Twenty-One",
        "She saw Éowyn in Reykjavík. Then Éowyn’s friend met O’Neill.",
        "Mira waved. Mira left. The sun set. The rain fell.",
        "We called NASA and the U.N. from São-Paulo.",
    )
    result = find_terms(book)
    terms = result["terms"]
    assert [t["word"] for t in terms] == [
        "Éowyn",
        "Mira",
        "Reykjavík",
        "O’Neill",
        "NASA",
        "U.N.",
        "São-Paulo",
    ]
    assert [t["count"] for t in terms] == [2, 2, 1, 1, 1, 1, 1]
    assert result["total"] == 7 and result["next_offset"] is None
    assert all(t["reason"] and t["word"] in t["example"] for t in terms)


def test_silence_does_not_supply_terms_counts_or_examples(backend):
    book = make_book("We saw Zelda and NASA.", "We found Zelda.")
    with db.db() as con:
        pause, spoken = db.select_lines(con, book)["items"]
        db.change(con, "lines", pause["id"], dict(kind="silence"))
    (term,) = find_terms(book)["terms"]
    assert (term["word"], term["count"], term["line"]) == ("Zelda", 1, spoken["id"])


def test_current_script_only_and_bounded_examples(backend):
    book = make_book("HiddenOriginal HiddenOriginal")
    make_book("OtherBook OtherBook")
    text = "quiet " * 100 + "Zelda " + "night " * 100
    with db.db() as con:
        (line,) = db.select_lines(con, book)["items"]
        db.change(con, "lines", line["id"], dict(text=text))
    (term,) = find_terms(book)["terms"]
    assert term["word"] == "Zelda"
    assert term["line"] == line["id"] and term["chapter"] == line["chapter"]
    assert term["example"] in text and "Zelda" in term["example"]
    assert len(term["example"]) <= 180


def test_excludes_covered_occurrences_only(backend):
    book = make_book("We met Éva and Ezra in New York with Lina.", "We saw Lina and Arlo.")
    other = make_book("We saw Arlo.")
    with db.db() as con:
        first, second = db.select_lines(con, book)["items"]
        for owner, word, scope, line in [
            (book, "éva", "global", ""),
            (book, "ezra", "book", ""),
            (book, "New York", "book", ""),
            (book, "Lina", "line", first["id"]),
            (other, "Arlo", "book", ""),
        ]:
            editing.save_word(
                con, owner, editing.Word(word=word, scope=scope, line=line, fallback="test")
            )
    terms = find_terms(book)["terms"]
    assert [(t["word"], t["count"], t["line"]) for t in terms] == [
        ("Lina", 1, second["id"]),
        ("Arlo", 1, second["id"]),
    ]


def test_stable_pagination_and_validation(backend):
    names = [f"Name{n}" for n in range(41)]
    book = make_book("We saw " + " ".join(names))
    first = find_terms(book)
    assert first == find_terms(book)
    second = find_terms(book, first["next_offset"])
    last = find_terms(book, second["next_offset"])
    assert [p["total"] for p in (first, second, last)] == [41] * 3
    assert [p["next_offset"] for p in (first, second, last)] == [20, 40, None]
    assert [t["word"] for p in (first, second, last) for t in p["terms"]] == names
    assert find_terms(book, 41) == dict(total=41, next_offset=None, terms=[])
    for bad in (-1, True, 1.5, "0"):
        with pytest.raises(ValueError):
            find_terms(book, bad)
    with pytest.raises(ValueError):
        find_terms("missing")


def test_normalized_names_preserve_first_spelling_and_heading_context(backend):
    book = make_book("Chapter Twenty-Four: Élodie", "They saw E\u0301lodie in Київ.")
    terms = find_terms(book)["terms"]
    assert [(t["word"], t["count"]) for t in terms] == [("Élodie", 2), ("Київ", 1)]
    assert terms[0]["example"] == "Chapter Twenty-Four: Élodie"
