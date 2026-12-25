"""Synthetic line timings, without speech models or recordings."""

import html
from copy import deepcopy

import pytest

from studio.export import _captions, _subtitles
from studio.export_audio import Chapter, Cue, Progress


def test_clause_break_with_character_weighted_timing():
    first = "The river was quiet under the moon."
    second = "Then a rustling sound drifted from the far bank."
    start, end = 123, 8812
    boundary = start + (end - start) * len(first) // (len(first) + len(second))
    a, b = _captions(f"{first} {second}", start, end)
    assert a == (start, boundary, first)
    assert b[:2] == (boundary, end)
    assert b[2].replace("\n", " ") == second
    assert len(b[2].splitlines()) == 2


@pytest.mark.parametrize("duration", [2399, 2400, 3650, 19007])
def test_dense_passage_limits_splits_and_keeps_every_word(duration):
    text = " ".join(f"café{i}" for i in range(80))
    cues = list(_captions(text, 703, 703 + duration))
    assert len(cues) == min(duration // 1200, (len(text) + 71) // 72)
    assert cues[0][0] == 703
    assert cues[-1][1] == 703 + duration
    assert all(right - left >= 1200 for left, right, _ in cues)
    assert [cue[1] for cue in cues[:-1]] == [cue[0] for cue in cues[1:]]
    assert [word for _, _, part in cues for word in part.split()] == text.split()


def test_unspaced_unicode_keeps_sentence_punctuation():
    sentence = "朝の光が静かな海を照らし、遠くの山の向こうから鳥たちの声が聞こえてきました。"
    cues = list(_captions(sentence * 3, 0, 10000))
    assert len(cues) > 1
    assert "".join(part for _, _, part in cues) == sentence * 3
    assert all(part[0] not in "、。" for _, _, part in cues)


def test_unbroken_token_is_never_sliced():
    text = "e\u0301👩‍🚀" * 30
    assert list(_captions(text, 100, 10100)) == [(100, 10100, text)]


def test_arabic_clause_preferred_over_nearer_space():
    first = "في صباح جميل خرجنا من البيت،"
    second = "ومشينا معًا على الطريق الطويل حتى وصلنا إلى البحر."
    a, b = _captions(f"{first} {second}", 0, 7000)
    assert a[2] == first
    assert b[2].replace("\n", " ") == second


def test_both_formats_share_boundaries_and_preserve_script(tmp_path):
    text = "The <sun> & sea shone in the west.\n\nThen Zoë saw the boats coming home across the bay."
    cues = [
        Cue({"text": text}, 24 * 53 + 12, 24 * 6123 + 11),
        Cue({"text": "  "}, 24 * 6150, 24 * 6200),
        Cue({"text": "朝\n\nBack home."}, 24 * 6321, 24 * 7000),
    ]
    chapters = [Chapter("Dawn", 0, 24 * 7100, cues)]
    original = deepcopy(chapters)
    for fmt in ("srt", "vtt"):
        path = tmp_path / f"book.{fmt}"
        _subtitles(chapters, path, Progress(None, None))
    assert chapters == original

    srt = (tmp_path / "book.srt").read_text(encoding="utf-8").strip().split("\n\n")
    header, *vtt = (tmp_path / "book.vtt").read_text(encoding="utf-8").strip().split("\n\n")
    assert header == "WEBVTT"
    assert len(srt) == len(vtt) == 3
    assert "&lt;sun&gt; &amp; sea" in vtt[0]
    for number, (sub, web) in enumerate(zip(srt, vtt, strict=True), 1):
        label, times, caption = sub.split("\n", 2)
        assert label == str(number)
        assert html.unescape(web) == times.replace(",", ".") + "\n" + caption
    assert vtt[0].startswith("00:00:00.054 --> ")
    assert " --> 00:00:06.123\n" in vtt[1]
    assert vtt[2] == "00:00:06.321 --> 00:00:07.000\n朝\nBack home."
