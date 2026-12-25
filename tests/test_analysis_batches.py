"""Synthetic books and a local stand-in for the connected casting provider."""

import json
from unittest.mock import Mock

import pytest

from studio import analysis, db, providers


def _book(*chapters):
    return db.save_book(
        {
            "chapters": [
                {"title": f"Part {i}", "source": "", "segments": segments}
                for i, segments in enumerate(chapters, 1)
            ]
        },
        title="Fixture",
    )


def _lines(book):
    with db.db() as con:
        return db.select_lines(con, book, limit=500)["items"]


def _numbers(payload):
    return [n for n, *_ in payload["story"] if n != "context"]


def _notes(numbers):
    return json.dumps({"lines": [[n, "Ada", "neutral", "natural", 1] for n in numbers]})


@pytest.fixture
def requests(backend, monkeypatch):
    sent = []
    provider = providers.Connection(name="Fake", kind="analysis", adapter="ollama", model="fixture")
    monkeypatch.setattr(providers, "lookup", lambda _: provider)

    def complete(p, prompt, *, last):
        assert p is provider
        assert len(prompt.encode()) < 13000
        payload = json.loads(prompt.removeprefix(analysis.PROMPT))
        sent.append((payload, last))
        return _notes(_numbers(payload))

    monkeypatch.setattr(providers, "complete", complete)
    return sent


def test_whole_book_context_stays_in_chapter(requests):
    book = _book(
        [{"text": "First only.", "review": "check"}, {"text": "First cue."}],
        [{"text": "Second cue."}, {"text": "Second only.", "review": "check"}],
    )
    analysis.analyze(book, "", "fake", True, Mock())
    (first, early), (second, last) = requests
    assert not early and last
    assert [r[:3] for r in first["story"]] == [
        [1, "Unknown", "First only."],
        ["context", "Unknown", "First cue."],
    ]
    assert [r[:3] for r in second["story"]] == [
        ["context", "Unknown", "Second cue."],
        [4, "Unknown", "Second only."],
    ]


def test_bounded_batches_keep_targets_and_relevant_aliases(requests):
    # Escapes and multi-byte characters count against the serialized input budget.
    texts = ["Lady Grey " + ('\u732b"\\' * 250) + str(i) for i in range(12)]
    book = _book([{"text": t, "review": "check"} for t in texts])
    with db.db() as con:
        db.actor_for(con, book, "Adelaide")
        for i in range(105):
            db.actor_for(con, book, f"Extra {i}")
        con.execute("UPDATE actors SET aliases=? WHERE name='Adelaide'", ("x" * 490 + ",Lady Grey",))
        con.execute("UPDATE books SET title=?", ("T" * 20000,))
    analysis.analyze(book, "", "fake", True, Mock())
    assert 1 < len(requests) < len(texts)
    numbered = []
    for payload, _ in requests:
        assert {"name": "Adelaide", "aliases": "Lady Grey"} in payload["cast"]
        numbered.extend((r[0], r[2]) for r in payload["story"] if r[0] != "context")
    assert numbered == list(enumerate(texts, 1))
    assert [line["text"] for line in _lines(book)] == texts
    count = len(requests)
    analysis.analyze(book, "", "fake", False, Mock())
    assert len(requests) == count


def test_single_oversized_line_keeps_original_and_flags_excerpt(requests):
    text = "Start " + "word " * 5000 + " said Ada."
    book = _book([{"text": text}])
    analysis.analyze(book, "", "fake", False, Mock())
    [(payload, _)] = requests
    excerpt = payload["story"][0][2]
    assert excerpt.startswith("Start ") and excerpt.endswith(" said Ada.") and "[...]" in excerpt
    [line] = _lines(book)
    assert line["original"] == line["text"] == text
    assert "excerpt" in line["review"]


@pytest.mark.parametrize("bad", [True, "0.9", 10**400, None])
def test_invalid_batch_stops_once_and_resumes_at_failed_batch(requests, monkeypatch, bad):
    book = _book([{"text": "Done."}], [{"text": "Again."}, {"text": "Also."}], [{"text": "Later."}])
    invalid = json.dumps(
        {"lines": [[2, "Bad", "neutral", "natural", 1], [3, "Ada", "neutral", "natural", bad]]}
    )
    with monkeypatch.context() as patch:
        complete = Mock(side_effect=[_notes([1]), invalid])
        patch.setattr(providers, "complete", complete)
        with pytest.raises(ValueError, match="invalid casting notes"):
            analysis.analyze(book, "", "fake", False, Mock())
        assert complete.call_count == 2
    assert [line["speaker"] for line in _lines(book)] == ["Ada", "Unknown", "Unknown", "Unknown"]
    analysis.analyze(book, "", "fake", False, Mock())
    assert [_numbers(payload) for payload, _ in requests] == [[2, 3], [4]]


@pytest.mark.parametrize("speaker", ["Ada\x00", "\ud800", "Ada\tB"])
def test_invalid_labels_fail_before_database_write(speaker):
    with pytest.raises(ValueError, match="invalid casting notes"):
        analysis.parse_result(json.dumps({"lines": [[1, speaker, "neutral", "natural", 1]]}), {1})


def test_in_flight_edits_survive_valid_and_missing_notes(requests, monkeypatch):
    book = _book([{"text": "A"}, {"text": "B"}, {"text": "C"}])

    def complete(*args, **kwargs):
        with db.db() as con:
            con.execute("UPDATE lines SET manual=1, text='Updated', review='kept' WHERE idx=1")
            con.execute("UPDATE lines SET locked=1, audio='keep.wav', review='locked' WHERE idx=2")
        return _notes([1, 3])

    monkeypatch.setattr(providers, "complete", complete)
    analysis.analyze(book, "", "fake", False, Mock())
    edited, locked, other = _lines(book)
    assert edited["text"] == "Updated" and edited["review"] == "kept" and not edited["analyzed"]
    assert locked["audio"] == "keep.wav" and locked["review"] == "locked" and not locked["analyzed"]
    assert other["analyzed"] and other["speaker"] == "Ada"
