"""Test the published files with real FFmpeg/ffprobe and silent PCM fixtures."""

import csv
import json
import re
import shutil
import subprocess
import wave

import pytest
from PIL import Image

from studio.export import _timestamp, export_book
from studio.export_audio import Progress, _filename, _gain, ms, timeline

media_tools = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="FFmpeg and ffprobe are required for media integration tests",
)


def _fixture(path, frames, rate=24000):
    with wave.open(str(path), "wb") as file:
        file.setparams((1, 2, rate, 0, "NONE", "none"))
        file.writeframes(bytes(frames * 2))
    return str(path)


@pytest.fixture
def book(tmp_path):
    recording = _fixture(tmp_path / "take.wav", 24_000)
    return {
        "title": "The Café #4 / Dawn",
        "author": "Elena Lee",
        "series": "Station 7",
        "cover": "",
        "characters": [{"name": "Kit", "voice": "local:2", "reference": recording}],
        "pronunciations": [{"word": "Kit", "ipa": "/kɪt/", "fallback": "Kit"}],
        "chapters": [
            {
                "title": r"Night = A; B # C \ Part 1",
                "segments": [
                    {
                        "speaker": "Kit",
                        "text": "The <sun> & sea.",
                        "audio": recording,
                        "before": 50,
                        "pause": 200,
                    },
                    {"kind": "silence", "audio": "", "text": "", "before": 50, "pause": 100},
                ],
            },
            {
                "title": "朝",
                "segments": [
                    {
                        "speaker": "Narrator",
                        "text": "朝\n\nSecond line.",
                        "audio": recording,
                        "pause": 20,
                    },
                ],
            },
        ],
    }


def _probe(path):
    return json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-show_chapters",
                "-of",
                "json",
                str(path),
            ]
        )
    )


@media_tools
def test_complete_book(book, tmp_path):
    cover = tmp_path / "art.png"
    Image.new("RGBA", (130, 120)).save(cover)
    book["cover"] = str(cover)
    dst = tmp_path / "My export"
    reports = []
    formats = ["m4b", "mp3", "chapters", "wav", "flac", "srt", "vtt", "json", "csv", "html"]
    paths = export_book(book, dst, formats, progress=lambda done, _total, _text: reports.append(done))
    assert reports == sorted(reports) and reports[-1] == 1000
    assert all(path.is_file() for path in paths)
    assert paths[0].suffix == ".m4b"
    assert not list(tmp_path.glob(".export-*"))
    assert (dst / "Audiobook" / "Cover.jpg").is_file()
    for fmt, codec in [("m4b", "aac"), ("mp3", "mp3"), ("wav", "pcm_s16le"), ("flac", "flac")]:
        path = dst / "Audiobook" / f"The Café #4 Dawn.{fmt}"
        info = _probe(path)
        tags = info["format"]["tags"]
        assert tags["title"] == book["title"]
        assert tags["artist"] == book["author"]
        assert float(info["format"]["duration"]) == pytest.approx(2.42, abs=0.055)
        assert info["streams"][0]["codec_name"] == codec
        if fmt != "wav":
            assert any(s["disposition"]["attached_pic"] for s in info["streams"])
        if fmt in {"m4b", "mp3"}:
            assert [ch["tags"]["title"] for ch in info["chapters"]] == [
                ch["title"] for ch in book["chapters"]
            ]
            assert float(info["chapters"][1]["start_time"]) == pytest.approx(1.4)
    with wave.open(str(dst / "Audiobook" / "The Café #4 Dawn.wav"), "rb") as file:
        assert file.getnframes() == 58_080
    tracks = sorted((dst / "Chapters").glob("*.mp3"))
    assert len(tracks) == 2
    for i, track in enumerate(tracks, 1):
        assert track.name.startswith(f"0{i} - ")
        info = _probe(track)
        assert info["format"]["tags"]["track"] == f"{i}/2"
        assert info["format"]["tags"]["title"] == book["chapters"][i - 1]["title"]
        assert float(info["format"]["duration"]) == pytest.approx([1.4, 1.02][i - 1], abs=0.055)


@media_tools
def test_read_along_html_is_local_and_text_safe(book, tmp_path):
    text = "</script><script>throw 1;</script>"
    book["chapters"][1]["segments"][0]["text"] = text
    dst = tmp_path / "out"
    paths = export_book(book, dst, ["html"])
    page = (dst / "Read along.html").read_text(encoding="utf-8")
    assert len(paths) == 2 and any(p.suffix == ".mp3" for p in paths)
    assert 'src="Audiobook/The%20Caf%C3%A9%20%234%20Dawn.mp3"' in page
    assert text not in page and "https://" not in page
    data = json.loads(re.search(r'type="application/json">(.*?)</script>', page)[1])
    assert data[1]["lines"] == [[1400, 2400, "Narrator", text]]


def test_timing_ignores_pauses_in_captions(book, tmp_path):
    dst = tmp_path / "timing"
    export_book(book, dst, ["srt", "vtt"])
    assert (dst / "Subtitles" / "Audiobook.srt").read_text(encoding="utf-8") == (
        "1\n00:00:00,050 --> 00:00:01,050\nThe <sun> & sea.\n\n"
        "2\n00:00:01,400 --> 00:00:02,400\n朝\nSecond line.\n\n"
    )
    vtt = (dst / "Subtitles" / "Audiobook.vtt").read_text(encoding="utf-8")
    assert vtt.startswith("WEBVTT\n\n00:00:00.050 --> 00:00:01.050\nThe &lt;sun&gt; &amp; sea.")
    assert _timestamp(60 * 3600_000 + 807, True) == "60:00:00.807"


def test_large_book_and_submillisecond_rounding(tmp_path):
    clip = {"audio": _fixture(tmp_path / "tiny.wav", 250)}
    # 60 hours exceeds both a RIFF/WAV size field and 32-bit sample counts.
    silence = {"kind": "silence", "pause": 60 * 3600_000}
    book = {"chapters": [{"segments": [silence] + [clip] * 300}]}
    (chapter,) = timeline(book, Progress(None, None))
    assert ms(chapter.end) == 60 * 3600_000 + 3125


@media_tools
def test_m4b_chapters_beyond_nero_atom_limit(tmp_path):
    book = {
        "title": "Many chapters",
        "chapters": [
            {"title": f"Part {i}", "segments": [{"kind": "silence", "pause": 100}]}
            for i in range(1, 301)
        ],
    }
    (path,) = export_book(book, tmp_path / "out", ["m4b"])
    chapters = _probe(path)["chapters"]
    assert len(chapters) == 300
    assert chapters[-1]["tags"]["title"] == "Part 300"
    assert float(chapters[-1]["end_time"]) == pytest.approx(30.0)


def test_stop_at_final_progress_does_not_publish(book, tmp_path):
    def stop_on_finish(done, total, _message):
        if done == total:
            raise InterruptedError

    dst = tmp_path / "out"
    with pytest.raises(InterruptedError):
        export_book(book, dst, ["json"], progress=stop_on_finish)
    assert not dst.exists() and not list(tmp_path.glob(".export-*"))


def test_script_only_before_render(book, tmp_path):
    line = book["chapters"][0]["segments"][0]
    line.update(text="=1+1", audio="", speaker="@actor", locked=True, extra_details={"who": "Kit"})
    dst = tmp_path / "script"
    export_book(book, dst, ["csv", "json"])
    script = dst / "Script"
    raw = (script / "Dialogue.json").read_text(encoding="utf-8")
    assert str(tmp_path).replace("\\", "\\\\") not in raw
    assert json.loads(raw)["chapters"][0]["segments"][0] == line
    assert json.loads((script / "Characters.json").read_text(encoding="utf-8")) == [
        {"name": "Kit", "voice": "local:2"}
    ]
    assert (
        json.loads((script / "Pronunciations.json").read_text(encoding="utf-8"))
        == book["pronunciations"]
    )
    with (script / "Dialogue.csv").open(encoding="utf-8-sig", newline="") as file:
        row = next(csv.DictReader(file))
        assert row["speaker"] == "'@actor" and row["text"] == "'=1+1"
    with pytest.raises(ValueError, match="Missing audio"):
        export_book(book, tmp_path / "incomplete", ["m4b"])
    with pytest.raises(FileExistsError):
        export_book(book, dst, ["json"])
    assert (script / "Dialogue.json").read_text(encoding="utf-8") == raw


def test_invalid_audio_rejected(book, tmp_path):
    line = book["chapters"][0]["segments"][0]
    line["audio"] = _fixture(tmp_path / "wrong.wav", 123, rate=8000)
    with pytest.raises(ValueError, match="24 kHz"):
        export_book(book, tmp_path / "out", ["srt"])
    line["audio"] = _fixture(tmp_path / "empty.wav", 0)
    with pytest.raises(ValueError, match="empty"):
        export_book(book, tmp_path / "out", ["wav"])


@media_tools
def test_cancel_during_encoding_and_truncated_audio(book, tmp_path):
    started = False

    def update(_done, _total, message):
        nonlocal started
        started = "Encoding" in message

    dst = tmp_path / "out"
    with pytest.raises(InterruptedError):
        export_book(book, dst, ["m4b"], progress=update, cancelled=lambda: started)
    assert not dst.exists() and not list(tmp_path.glob(".export-*"))
    path = tmp_path / "take.wav"
    path.write_bytes(path.read_bytes()[:-200])
    with pytest.raises(ValueError, match="cut short"):
        export_book(book, dst, ["m4b"])
    assert not dst.exists() and not list(tmp_path.glob(".export-*"))


def test_gain_and_safe_names():
    assert _gain("I: -27.2 LUFS\n Peak: -17.0 dBFS") == pytest.approx(8.2)
    assert _gain("I: -27.2 LUFS\n Peak: -2.0 dBFS") == -1.0
    assert _gain("I: -70.0 LUFS\n Peak: -inf dBFS") == 0
    assert _filename("NUL.txt") == "_NUL.txt"
    assert _filename(r"..\../a:b?") == "a b"
