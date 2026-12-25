"""Exercise the local voice library without loading models or contacting providers."""

import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from studio import audio, db, engines, fish, narrators, work


def sample(seconds=1):
    stream = io.BytesIO()
    sf.write(stream, np.full(seconds * 24000, 500, dtype=np.int16), 24000, format="WAV")
    return stream.getvalue()


@pytest.fixture
def installed(monkeypatch):
    models = set()
    monkeypatch.setattr(narrators, "breeze_ready", lambda: "breeze" in models)
    monkeypatch.setattr(fish, "ready", lambda: "fish" in models)
    monkeypatch.setattr(engines, "qwen_ready", lambda mode="base": mode in models)
    return models


@pytest.fixture
def backend(tmp_path, monkeypatch, installed):
    monkeypatch.setenv("AUTOBOOK_HOME", str(tmp_path))
    monkeypatch.setattr(engines, "ROOT", tmp_path / "models")
    monkeypatch.setattr(db, "ROOT", tmp_path)
    for key in ("MEDIA", "ORIGINALS", "EXPORTS"):
        monkeypatch.setattr(db, key, tmp_path / key.lower())
    monkeypatch.setattr(audio, "MEDIA", db.MEDIA)
    from studio import api

    monkeypatch.setattr(api, "ROOT", tmp_path)
    monkeypatch.setattr(api, "MEDIA", db.MEDIA)
    db.init()
    return api


@pytest.fixture
def client(backend):
    with TestClient(backend.app, headers={"x-studio-key": backend.TOKEN}) as test:
        yield test


def upload(client, transcript):
    return client.post(
        "/api/voices",
        data={"name": "Tamsin", "transcript": transcript},
        files={"file": ("take.wav", sample(), "audio/wav")},
    )


@pytest.mark.parametrize("engine", ["breeze", "fish"])
def test_import_without_qwen_and_reuse_across_engines(client, installed, engine):
    assert upload(client, "A little farther.").status_code == 400
    installed.add(engine)
    setup = client.get("/api/setup").json()
    assert setup["clone"] and setup["reference_engines"] == [engine]
    assert setup["design"] == (engine == "breeze")
    assert "transcript" in upload(client, "   ").json()["detail"]
    saved = upload(client, "A little farther.").json()
    key = saved["voice"]
    assert key.startswith("library:")
    assert [v["id"] for v in audio.catalog() if v["available"]] == [f"{engine}:{key}"]
    installed.update({"breeze", "fish", "base"})
    variants = [v for v in audio.catalog() if v["name"] == "Tamsin" and v["available"]]
    assert {v["id"] for v in variants} == {key, f"breeze:{key}", f"fish:{key}"}
    assert {v["audio"] for v in variants} == {saved["audio"]}
    (db.MEDIA / saved["audio"]).unlink()
    assert not any(v["available"] for v in audio.catalog() if v["name"] == "Tamsin")


def test_qwen_can_still_use_a_sample_without_a_transcript(client, installed):
    installed.update({"breeze", "fish", "base"})
    key = upload(client, "").json()["voice"]
    assert [v["id"] for v in audio.catalog() if v["name"] == "Tamsin"] == [key]
    for engine in ("breeze", "fish"):
        with pytest.raises(ValueError, match="transcript"):
            audio.preview({}, f"{engine}:{key}", "Hello.", [])


def test_custom_voices_only_read_the_saved_sample(client, installed, monkeypatch, tmp_path):
    installed.update({"breeze", "fish", "base"})
    saved = upload(client, "I remember the shore.").json()
    calls = []

    def capture(output, worker, **kwargs):
        calls.append((worker, kwargs))
        output.write_bytes(sample())

    monkeypatch.setattr(engines, "_write", capture)
    monkeypatch.setattr(engines, "_fish", lambda text, output, **kw: capture(output, fish, **kw))
    monkeypatch.setattr(narrators, "reference", lambda *_: pytest.fail("Looked up a stock voice"))
    key = saved["voice"]
    for prefix, worker in (("breeze:", engines._breeze), ("fish:", fish), ("", engines._qwen)):
        audio.preview({}, prefix + key, "Today, I went back.", [], direction="Gently")
        actual, request = calls[-1]
        assert actual is worker
        assert Path(request["reference"]) == db.MEDIA / saved["audio"]
        assert request["transcript"] == "I remember the shore."
        assert request["instruct"] == ("Gently" if prefix else "")

    outside = tmp_path / "other.wav"
    outside.write_bytes(sample())
    for engine in ("breeze", "fish"):
        with pytest.raises(ValueError):
            audio.preview({}, f"{engine}:library:{outside}", "Hello.", [])
        with pytest.raises(ValueError):
            engines.synthesize(f"{engine}:{key}", "Hello.", tmp_path / "line.wav")
    with db.db() as con:
        db.change(con, "voices", key, {"audio": str(outside)})
    with pytest.raises(ValueError, match="missing"):
        audio.preview({}, "fish:" + key, "Hello.", [])
    assert len(calls) == 3


def test_local_design_choices_and_qwen_default(backend, installed, monkeypatch):
    installed.add("breeze")
    calls = []

    def capture(output, worker, **kwargs):
        calls.append((worker, kwargs))
        output.write_bytes(sample())

    monkeypatch.setattr(engines, "_write", capture)
    fields = dict(kind="design", name="Sal", description="Warm alto", text="The sea was calm.", seed=9)
    assert backend.setup()["design_engines"] == ["breeze"]
    saved = work.perform(backend.Action(**fields, design_engine="breeze"), work.Job())
    assert calls[-1] == (engines._breeze, dict(instruct="Warm alto", text="The sea was calm.", seed=9))
    installed.update({"fish", "voicedesign", "base"})
    assert backend.setup()["design_engines"] == ["breeze", "qwen"]
    assert f"fish:{saved['voice']}" in {v["id"] for v in audio.catalog() if v["available"]}
    work.perform(backend.Action(**fields), work.Job())
    assert calls[-1][0] is engines._qwen
    assert calls[-1][1]["mode"] == "voicedesign"
    with pytest.raises(ValueError):
        backend.Action(**fields, design_engine="fish")


def test_design_does_not_pair_a_truncated_clip_with_a_long_script(backend, installed, monkeypatch):
    installed.add("breeze")
    monkeypatch.setattr(engines, "_write", lambda out, *a, **kw: out.write_bytes(sample(26)))
    with pytest.raises(ValueError, match="25 seconds"):
        audio.add_voice("Sal", "Warm alto", "A very long passage.", design_engine="breeze")
    assert not list(db.MEDIA.iterdir())
