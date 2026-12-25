"""Synthetic scripts for cast audition suggestions."""

import pytest

from studio import db, editing, scenes
from studio.highlights import suggest_scenes

pytestmark = pytest.mark.usefixtures("backend")


def _book(*chapters):
    return db.save_book(
        dict(
            chapters=[
                dict(title=f"Chapter {i}", source="", segments=lines)
                for i, lines in enumerate(chapters, 1)
            ]
        )
    )


def _line(speaker, text, **fields):
    return dict(
        speaker=speaker,
        text=text,
        kind="narration" if speaker == "Narrator" else "dialogue",
        **fields,
    )


def _exchange(label, **fields):
    return [
        _line("Ada", f"Where is the {label}?", **fields),
        _line("Ben", "You have it.", **fields),
        _line("Ada", "I do?", **fields),
        _line("Ben", "Check your pocket.", **fields),
    ]


def test_prefers_clear_exchanges_and_scopes_chapter():
    book = _book(
        _exchange("key", confidence=0.45),
        _exchange("gem", review="Check speaker"),
        _exchange("ring")[:2],
        _exchange("coin"),
    )
    result = suggest_scenes(book)
    assert result == suggest_scenes(book)
    picks = result["scenes"]
    assert len(picks) == 3
    assert [pick["number"] for pick in picks[:2]] == [4, 3]
    assert picks[0]["speakers"] == ["Ada", "Ben"]
    assert "coin" in picks[0]["excerpt"]
    assert "Check the speaker" in picks[2]["reason"]
    assert suggest_scenes(book, picks[1]["chapter"]) == {"scenes": [picks[1]]}
    with pytest.raises(ValueError):
        suggest_scenes(_book(_exchange("box")), picks[0]["chapter"])
    with pytest.raises(ValueError):
        suggest_scenes("missing")


def test_solo_ranks_by_passage_length_and_preserves_labels():
    book = _book(
        _exchange("key"),
        [
            _line("Unknown", "The wind had died down. " * 6, confidence=0.2),
            _line("Ada", "We can leave before dawn. " * 6, review="Check speaker"),
        ],
        [_line("Narrator", "Morning came. " * 14)],
    )
    editing.set_solo(book, True)
    picks = suggest_scenes(book)["scenes"]
    assert [pick["number"] for pick in picks] == [2, 3, 1]
    assert picks[0]["speakers"] == ["Unknown", "Ada"]
    assert picks[2]["speakers"] == ["Ada", "Ben"]
    assert all(
        pick["reason"] == "Listen for natural phrasing and pacing in a single voice." for pick in picks
    )


def test_keeps_attribution_and_internal_pause_with_tied_indices():
    lines = [
        _line("Ada", "Ready?"),
        _line("Narrator", "she asked."),
        dict(kind="silence", text="*" * 3100),
        _line("Ben", "Yes."),
        _line("Ada", "Let's go."),
    ]
    book = _book(lines)
    with db.db() as con:
        con.execute("UPDATE lines SET idx=8")
    (pick,) = suggest_scenes(book)["scenes"]
    assert pick["idx"] == 8
    assert pick["count"] == 5
    assert pick["speakers"] == ["Ada", "Narrator", "Ben"]
    assert pick["excerpt"] == "Ready? she asked. Yes. Let's go."
    selection = scenes.select_scene(book, pick["first_line"], pick["count"])
    assert [line["text"] for line in selection] == [line["text"] for line in lines]


def test_disjoint_replayable_passages_in_one_long_chapter():
    book = _book([line for i in range(1000) for line in _exchange(f"item {i}")])
    picks = suggest_scenes(book)["scenes"]
    assert len(picks) == 3
    used = set()
    for pick in picks:
        selection = scenes.select_scene(book, pick["first_line"], pick["count"])
        assert selection[0]["idx"] == pick["idx"]
        assert selection[0]["chapter"] == pick["chapter"]
        assert selection[0]["number"] == pick["number"]
        ids = {line["id"] for line in selection}
        assert used.isdisjoint(ids)
        used.update(ids)


def test_narration_fallback_and_identical_excerpts():
    passage = [_line("Narrator", "Once upon a time. " * 15)]
    book = _book(passage, passage, [_line("Narrator", "Another day.")])
    picks = suggest_scenes(book)["scenes"]
    assert [pick["number"] for pick in picks] == [1, 3]
    assert all(pick["speakers"] == ["Narrator"] for pick in picks)
    assert all(0 < len(pick["excerpt"]) <= 180 and pick["reason"] for pick in picks)


def test_no_unusable_passages_and_exact_character_limit():
    book = _book(
        [dict(kind="silence", text="***"), _line("Narrator", "   ")],
        [_line("Narrator", "x" * 3001)],
    )
    assert suggest_scenes(book) == {"scenes": []}
    book = _book([_line("Narrator", "x" * 3000), _line("Narrator", "y" * 3000)])
    assert [p["count"] for p in suggest_scenes(book)["scenes"]] == [1, 1]


def test_does_not_invent_exchanges_across_boundaries_or_unknowns():
    book = _book(
        [_line("Ada", "One."), _line("Ben", "Two.", scene=2)],
        [_line("Unknown", "Three."), _line("Ada", "Four.")],
        [_line("Ada", "Five."), _line("Narrator", "She stood.")],
    )
    (pick,) = suggest_scenes(book)["scenes"]
    assert pick["number"] == 3
    assert pick["speakers"] == ["Ada", "Narrator"]
