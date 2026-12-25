import pytest

from studio import db, editing
from studio.pronunciation import Lexicon


@pytest.fixture
def con(backend):
    with db.db() as conn:
        for book, series in [("Book", "Saga"), ("book", "saga"), ("other", "Elsewhere")]:
            db.add(conn, "books", dict(id=book, series=series))
            db.add(conn, "chapters", dict(id=book, book=book))
        db.add(conn, "actors", dict(id="actor", book="Book", name="Claire"))
        yield conn


def record(con, key, text, book="Book", speaker="Claire", locked=False):
    db.add(
        con,
        "lines",
        dict(
            id=key,
            chapter=book,
            speaker=speaker,
            text=text,
            locked=locked,
            audio="take.wav",
            seconds=2,
            issue="review",
        ),
    )


def invalidated(con):
    return {r[0] for r in con.execute("SELECT id FROM lines WHERE audio='' AND seconds=0 AND issue=''")}


def spoken(con, key):
    line = db.one(con, "SELECT * FROM lines WHERE id=?", key)
    book = db.one(con, "SELECT * FROM books WHERE id=?", line["chapter"])
    return Lexicon(db.dictionary(con, book)).apply(line, False)[0]


@pytest.mark.parametrize(
    "written,first,second,unrelated",
    [
        ("Straße", "STRASSE", "straße", "Straßen"),
        ("O’Neill", "O'NEILL", "o’neill", "O’Neills"),
        ("Cafe\u0301", "CAFÉ", "cafe\u0301", "Cafe"),
    ],
)
def test_equivalent_save_noop_replace_and_delete(con, written, first, second, unrelated):
    record(con, "line", written)
    record(con, "locked", written, locked=True)
    record(con, "unrelated", unrelated)
    record(con, "different", written, book="book")
    assert editing.save_word(con, "Book", editing.Word(word=first, fallback="one"))
    assert invalidated(con) == {"line"}
    previous = db.one(con, "SELECT * FROM words")
    con.execute("UPDATE lines SET audio='new.wav' WHERE id='line'")
    assert not editing.save_word(con, "Book", editing.Word(word=second, fallback="one"))
    assert db.rows(con, "SELECT * FROM words") == [previous]
    assert not invalidated(con)
    assert editing.save_word(con, "Book", editing.Word(word=second, fallback="two"))
    assert invalidated(con) == {"line"}
    assert spoken(con, "line") == "two"
    (rule,) = db.rows(con, "SELECT * FROM words")
    con.execute("UPDATE lines SET audio='new.wav' WHERE id='line'")
    editing.affected(con, rule)
    con.execute("DELETE FROM words WHERE id=?", (rule["id"],))
    assert invalidated(con) == {"line"}
    assert spoken(con, "line") == written
    assert db.one(con, "SELECT audio FROM lines WHERE locked=1")["audio"] == "take.wav"


def test_scope_precedence_exact_ids_and_overlapping_phrases(con):
    record(con, "Line", "Straße")
    record(con, "line", "Straße")
    record(con, "paul", "Straße", speaker="Paul")
    record(con, "phrase", "Alte Straße", speaker="Paul")
    record(con, "second", "Straße", book="book")
    record(con, "third", "Straße", book="other")

    def save(scope, expected, **fields):
        con.execute("UPDATE lines SET audio='take.wav'")
        rule = editing.Word(word="STRASSE", scope=scope, fallback=scope, **fields)
        assert editing.save_word(con, "Book", rule)
        assert invalidated(con) == expected
        for key in expected:
            assert spoken(con, key) == scope

    editing.save_word(con, "Book", editing.Word(word="Alte Straße", fallback="phrase"))
    save("line", {"Line"}, line="Line")
    save("actor", {"line"}, actor="Claire")
    save("book", {"paul"})
    save("series", {"second"})
    save("global", {"third"})
    editing.save_word(con, "book", editing.Word(word="Straße", fallback="second book"))
    assert spoken(con, "second") == "second book"
    assert spoken(con, "paul") == "book"
    assert spoken(con, "phrase") == "phrase"
    assert spoken(con, "Line") == "line"


def test_no_partial_fold_or_combining_mark_matches(con):
    record(con, "partial", "ß İ Cafe\u0301 कि")
    for word in ["s", "i", "Cafe", "क"]:
        editing.save_word(con, "Book", editing.Word(word=word, fallback="wrong"))
    assert not invalidated(con)


def test_bulk_equivalents_use_last_value_and_one_dictionary_pass(con):
    record(con, "target", "Straße")
    record(con, "locked", "Straße", locked=True)
    entries = [editing.Word(word=f"Term{i}", fallback="term") for i in range(3000)]
    entries += [
        editing.Word(word="Straße", fallback="old"),
        editing.Word(word="STRASSE", fallback="new"),
    ]
    reads = []

    def trace(sql):
        if sql.startswith("SELECT") and "FROM words" in sql:
            reads.append(sql)

    con.set_trace_callback(trace)
    editing.bulk_words(con, "Book", entries)
    con.set_trace_callback(None)
    assert len(reads) <= 2
    assert con.execute("SELECT count(*) FROM words").fetchone()[0] == 3001
    assert invalidated(con) == {"target"}
    assert spoken(con, "target") == "new"
    con.execute("UPDATE lines SET audio='new.wav'")
    editing.bulk_words(con, "Book", entries)
    assert not invalidated(con)


def test_legacy_duplicates_replaced_together_and_ipa_uses_original_text(con):
    record(con, "line", "O’Neill")
    for key, word, ipa in [("old", "O'Neill", "old"), ("new", "O’Neill", "new")]:
        db.add(con, "words", dict(id=key, scope="book", owner="Book", word=word, ipa=ipa, fallback=""))
    assert editing.save_word(con, "Book", editing.Word(word="o'neill", ipa="new"))
    assert invalidated(con) == {"line"}
    (rule,) = db.rows(con, "SELECT * FROM words")
    line = db.one(con, "SELECT * FROM lines WHERE id='line'")
    assert Lexicon([rule]).apply(line, True) == ("O’Neill", {"O’Neill": "new"})
    con.execute("UPDATE lines SET audio='new.wav'")
    assert editing.save_word(con, "Book", editing.Word(word="O’Neill", ipa="revised"))
    assert invalidated(con) == {"line"}
