"""Check reference sharing, worker lifetime and blind audition playback."""

import io
import os
from pathlib import Path

import httpx
import numpy as np
import pytest
import soundfile as sf

from studio import audio, engines, fish, narrators


@pytest.fixture(autouse=True)
def release():
    yield
    engines.release()


@pytest.fixture
def models(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "ROOT", tmp_path)
    monkeypatch.setattr(audio, "MEDIA", tmp_path)
    for filename in (
        "breeze/breeze-tts-2-f16.gguf",
        "breeze/bin/libbreeze.dll",
        "fish/s2-pro-Q8_0.gguf",
        "fish/mmproj-s2-pro-BF16.gguf",
        "fish/bin/llama-server.exe",
        "fish/bin/ggml-vulkan.dll",
    ):
        file = tmp_path / filename
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()
    return tmp_path


def test_mixed_cast_loads_each_large_engine_once_per_chapter_without_editing_script():
    actors = {
        s: {"voice": v}
        for s, v in zip(
            "abceq",
            ("breeze:marin", "fish:hollis", "mesmer:hugh", "external:test:amy", "library:123"),
            strict=True,
        )
    }
    order = "abceabaqbbqa"
    lines = [{"speaker": speaker, "number": number} for number in (1, 2) for speaker in order]
    todo = list(audio._recording_order(lines, actors))
    assert "".join(line["speaker"] for line in lines) == order * 2
    assert "".join(line["speaker"] for line in todo) == "aaceaabbbbqq" * 2
    assert [line["number"] for line in todo] == [line["number"] for line in lines]
    assert {id(line) for line in lines} == {id(line) for line in todo}


def test_shared_cast_is_prepared_once(models, monkeypatch):
    requests = []

    def synth(**kw):
        requests.append(kw)
        return np.arange(24000, dtype="<i2").tobytes()

    monkeypatch.setattr(engines._breeze, "request", synth)
    assert not narrators.catalog()
    for _ in range(2):
        narrators.prepare_voices(breeze=True, fish=True)
    assert len(requests) == 2
    assert {r["text"] for r in requests} == {narrators.PROMPT}
    assert {v["id"] for v in narrators.catalog()} == {
        "breeze:hollis",
        "breeze:marin",
        "fish:hollis",
        "fish:marin",
    }
    assert narrators.reference("breeze", "hollis") == narrators.reference("fish", "hollis")
    (models / "fish/mmproj-s2-pro-BF16.gguf").unlink()
    assert all(v["engine"] == "breeze" for v in narrators.catalog())
    with pytest.raises(ValueError, match="missing"):
        narrators.reference("fish", "hollis")
    with pytest.raises(ValueError, match="Unknown narrator"):
        narrators.reference("breeze", "../other")


def test_fish_only_reference_survives_reinstall(models, monkeypatch):
    calls = []

    def record(text, output, **kwargs):
        calls.append(text)
        sf.write(output, np.arange(24000, dtype=np.int16), 24000)

    monkeypatch.setattr(fish, "synthesize", record)
    for _ in range(2):
        narrators.prepare_voices(breeze=False, fish=True)
    assert calls == [narrators.PROMPT]
    assert [v["id"] for v in narrators.catalog()] == ["fish:rowan"]


def test_switching_engines_releases_gpu_and_preserves_reference(models, monkeypatch):
    ref = models / "narrators/hollis.wav"
    ref.parent.mkdir()
    ref.touch()
    events = []

    def run_breeze(**kw):
        assert Path(kw["reference"]) == ref
        assert kw["transcript"] == narrators.PROMPT
        events.append("breeze")
        return bytes(48000)

    def run_fish(text, output, **kw):
        assert kw["reference"] == ref
        assert kw["transcript"] == narrators.PROMPT
        assert kw["seed"] == 9
        events.append("fish")

    monkeypatch.setattr(engines._breeze, "request", run_breeze)
    monkeypatch.setattr(engines._breeze, "stop", lambda: events.append("stop breeze"))
    monkeypatch.setattr(fish, "synthesize", run_fish)
    monkeypatch.setattr(fish, "stop", lambda: events.append("stop fish"))
    for engine in ("breeze", "fish", "breeze"):
        engines.synthesize(engine + ":hollis", "Read this.", models / "line.wav", seed=9)
    assert events == ["stop fish", "breeze", "stop breeze", "fish", "stop fish", "breeze"]
    with pytest.raises(ValueError, match="Mandarin"):
        engines.synthesize("breeze:hollis", "Bonjour.", models / "line.wav", language="French")


def test_preview_measures_playback_without_mutating_the_cached_take(backend, models, monkeypatch):
    ref = models / "narrators/hollis.wav"
    ref.parent.mkdir()
    ref.touch()
    requests = []

    def record(**kw):
        requests.append(kw)
        return np.arange(24000, dtype="<i2").tobytes()

    monkeypatch.setattr(engines._breeze, "request", record)
    monkeypatch.setattr(audio, "loudness", lambda path: -20.4)
    args = ({}, "breeze:hollis", "A tale.", [])
    first = audio.preview(*args)
    second = audio.preview(*args, audition=True)
    assert len(requests) == 1
    assert second == dict(first, loudness=-20.4)
    os.utime(ref, (100, 100))
    assert audio.preview(*args)["audio"] != first["audio"]
    assert len(requests) == 2


def test_fish_protocol_validates_before_saving(tmp_path, monkeypatch):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(4096), 44100, format="WAV")
    data = buf.getvalue()
    ref = tmp_path / "ref.wav"
    ref.write_bytes(data)
    dest = tmp_path / "response.wav"

    def fake(request):
        import json

        body = json.loads(request.content)
        assert request.url.path == "/tts"
        assert body["input"] == "[calm] This is a test."
        assert body["seed"] == 9
        assert body["speaker_ref_text"] == "Original."
        assert body["speaker_ref_b64"]
        return httpx.Response(200, content=data)

    with httpx.Client(transport=httpx.MockTransport(fake), base_url="http://test") as client:
        monkeypatch.setattr(fish, "_server", lambda: client)

        def record():
            fish.synthesize(
                "This is a test.", dest, reference=ref, transcript="Original.", seed=9, instruct="calm"
            )

        record()
        assert dest.read_bytes() == data
        data = b"broken"
        with pytest.raises(RuntimeError, match="invalid"):
            record()
        assert dest.read_bytes() == ref.read_bytes()


@pytest.mark.skipif(not os.environ.get("TEST_NARRATORS"), reason="needs installed models")
@pytest.mark.parametrize("model", ["breeze", "fish"])
def test_real_narrator(model, tmp_path):
    path = tmp_path / "test.wav"
    text = "The morning train was late, and the last of the snow had melted."
    engines.synthesize(model + ":hollis", text, path)
    finished = tmp_path / "take.wav"
    assert 2 < audio.finish(path, finished) < 16
    assert -50 < audio.loudness(finished) < 0
    if engines.audit_ready():
        assert engines.audit(text, finished) == ""
