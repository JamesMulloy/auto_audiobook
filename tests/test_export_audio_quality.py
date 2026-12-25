"""Exercise published audio using generated PCM only."""

import json
import shutil
import struct
import subprocess
import wave

import pytest

from studio.export import export_book
from studio.export_audio import RATE, _gain

media_tools = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="FFmpeg and ffprobe are required for media integration tests",
)


def _recording(path, pcm):
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "none"))
        file.writeframes(pcm)
    return str(path)


def _probe(path):
    return json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_format", "-show_chapters", "-of", "json", str(path)]
        )
    )


@media_tools
def test_chapter_titles_cannot_swallow_next_marker(tmp_path):
    # Half a millisecond extra in each take must accumulate before rounding.
    clip = _recording(tmp_path / "take.wav", struct.pack("<2h", 500, -500) * 6006)
    titles = ["朝 #1; a=b \\", "Café\r\n[CHAPTER]\nSTART=0", " \t ", "後記 📖"]
    expected = [titles[0], "Café [CHAPTER] START=0", "Chapter 3", titles[3]]
    book = {
        "title": "Été 🌊",
        "author": " 李\x00明 ",
        "series": "Mer\n#2",
        "chapters": [
            {"title": title, "segments": [{"audio": clip, "before": 5, "pause": 10}]}
            for title in titles
        ],
    }
    dst = tmp_path / "export"
    paths = export_book(book, dst, ["m4b", "mp3", "chapters"])
    assert len(paths) == 6
    for path in paths:
        info = _probe(path)
        tags = info["format"]["tags"]
        assert tags["album"] == book["title"]
        assert tags["artist"] == tags["album_artist"] == "李 明"
        assert tags["comment"] == "Series — Mer #2"
        assert tags["genre"] == "Audiobook"
        if path.parent == dst / "Chapters":
            number = int(path.name[:2])
            assert tags["title"] == expected[number - 1]
            assert tags["track"] == f"{number}/4"
            assert not info["chapters"]
        else:
            assert tags["title"] == book["title"]
            chapters = info["chapters"]
            assert [c["tags"]["title"] for c in chapters] == expected
            assert [float(c["start_time"]) for c in chapters] == pytest.approx([0, 0.516, 1.031, 1.547])
            assert float(chapters[-1]["end_time"]) == pytest.approx(2.062)


def test_gain_respects_both_peak_measurements():
    report = "I: -35.0 LUFS\nSample peak:\n Peak: -6.0 dBFS\nTrue peak:\n Peak: -1.0 dBFS"
    assert _gain(report) == -2


@media_tools
def test_short_intersample_burst_gets_headroom(tmp_path):
    # A quarter-rate sine sampled 45 degrees off its peaks. The samples alone
    # are below -3 dBFS, but the reconstructed waveform approaches full scale.
    burst = struct.pack("<4h", 21000, 21000, -21000, -21000) * 120
    clip = _recording(tmp_path / "burst.wav", bytes(4800) + burst + bytes(4800))
    book = {"title": "Burst", "chapters": [{"segments": [{"audio": clip}]}]}
    (path,) = export_book(book, tmp_path / "export", ["wav"])
    with wave.open(str(path), "rb") as file:
        assert file.getnframes() == 5280
        samples = struct.iter_unpack("<h", file.readframes(5280))
        assert 14000 < max(abs(value) for (value,) in samples) < 18000
