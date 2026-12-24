"""Fast adapter contracts, plus optional real local speech smoke tests."""

import hashlib
import os
import wave
from threading import Event

import numpy as np
import pytest

from studio import engines
from studio.engines_qwen import chunks
from tools import setup_voices


@pytest.fixture(autouse=True)
def shutdown_workers():
    yield
    engines.release()


def test_catalog_without_downloads(tmp_path, monkeypatch):
    monkeypatch.setattr(engines, "ROOT", tmp_path)
    voices = engines.catalog()
    assert len(voices) == len({v["id"] for v in voices}) == 19
    assert not any(v["available"] for v in voices)
    assert not engines.qwen_ready()
    assert not engines.audit_ready()
    with pytest.raises(RuntimeError, match="--audit"):
        engines.audit("Hello.", tmp_path / "take.wav")
    with pytest.raises(RuntimeError, match="--mesmer"):
        engines.synthesize("mesmer:edwin", "Hello.", tmp_path / "take.wav")
    with pytest.raises(RuntimeError, match="--qwen"):
        engines.synthesize("qwen:ryan", "Hello.", tmp_path / "take.wav")
    with pytest.raises(ValueError, match="Unknown voice"):
        engines.synthesize("mesmer:other", "Hello.", tmp_path / "take.wav")
    assert not list(tmp_path.iterdir())


def test_offline_requests_and_wav(tmp_path, monkeypatch):
    requests = []

    def record(self, **request):
        requests.append(request)
        return bytes(48_000)

    monkeypatch.setattr(engines._Worker, "request", record)
    monkeypatch.setattr(engines, "qwen_ready", lambda mode: True)
    monkeypatch.setattr(engines, "_mesmer_ready", lambda voice: True)
    output = tmp_path / "take.wav"
    engines.design("A quiet voice", "Look away.", output, seed=13)
    assert requests[-1]["mode"] == "voicedesign"
    assert requests[-1]["seed"] == 13
    engines.synthesize(
        "library:one",
        "Hello",
        output,
        reference=output,
        transcript="Look away.",
        instruct="Excited",
    )
    assert requests[-1]["mode"] == "base"
    assert requests[-1]["transcript"] == "Look away."
    assert not requests[-1]["instruct"]
    engines.synthesize("qwen:ryan", "Help!", output, instruct="Urgent")
    assert requests[-1]["mode"] == "customvoice"
    assert requests[-1]["instruct"] == "Urgent"
    engines.synthesize("mesmer:heart", "Èva", output, ipa={"Èva": "ˈɛvə"})
    assert requests[-1]["ipa"] == {"Èva": "ˈɛvə"}
    with wave.open(str(output)) as wav:
        assert wav.getparams()[:4] == (1, 2, 24000, 24000)


def test_runtime_bundle_requires_digest_and_pinned_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_voices, "ROOT", tmp_path)
    source, target = tmp_path / "qwen", tmp_path / "installed"
    source.mkdir()
    target.mkdir()
    bundle = tmp_path / "bundle.zip"
    for name in setup_voices.RUNTIME_FILES:
        (source / name).write_text(setup_voices.QWEN_SRC if name == "revision" else name)
    setup_voices.pack_runtime(bundle)
    good = hashlib.sha256(bundle.read_bytes()).hexdigest()
    with pytest.raises(RuntimeError, match="SHA-256"):
        setup_voices.unpack_runtime(bundle, "0" * 64, target)
    with monkeypatch.context() as patch:
        patch.setattr(setup_voices, "QWEN_SRC", "another-revision")
        with pytest.raises(RuntimeError, match="revision"):
            setup_voices.unpack_runtime(bundle, good, target)
    assert not list(target.iterdir())
    setup_voices.unpack_runtime(bundle, good, target)
    for name in setup_voices.RUNTIME_FILES:
        assert (target / name).read_bytes() == (source / name).read_bytes()


@pytest.mark.parametrize("text", ["The moon rose. " * 70, "海の向こうを見ている。" * 40, "f" * 1300])
def test_long_qwen_lines_keep_all_text(text):
    pieces = list(chunks(text))
    assert len(pieces) > 1
    assert "".join(pieces) == text
    assert all(0 < len(piece) <= 300 for piece in pieces)


def test_idle_releases_model_memory(tmp_path, monkeypatch):
    stopped = Event()
    monkeypatch.setattr(engines, "_IDLE_SECONDS", 0.05)
    monkeypatch.setattr(engines, "_mesmer_ready", lambda key: True)
    monkeypatch.setattr(engines._mesmer, "request", lambda **kwargs: bytes(9600))
    monkeypatch.setattr(engines._mesmer, "stop", stopped.set)
    engines.synthesize("mesmer:hugh", "The sun rose.", tmp_path / "clip.wav")
    assert stopped.wait(2)


def test_english_speech_checks_allow_spelling_and_report_likely_omissions():
    source = "Look out! The boat is sailing into the harbour."
    assert not engines._word_check(source, "Look out, the boat is sailing into the harbor.")
    assert "missing" in engines._word_check(source, "Look out, into the harbour.")
    assert "silence" in engines._word_check(source, "")
    assert "extra" in engines._word_check(source, source + source)
    assert "different" in engines._word_check(source, "Have you seen my keys anywhere?")
    assert not engines._word_check("No!", "Go!")


@pytest.mark.skipif(
    not engines.audit_ready() or not engines._mesmer_ready("edwin") or not engines._node(),
    reason="Install the optional transcription checker and Mesmer first",
)
def test_whisper_offline_scans_an_existing_recording(tmp_path):
    take = tmp_path / "line.wav"
    script = "The rain was over, and the moon looked down across the harbor."
    engines.synthesize("mesmer:edwin", script, take)
    original = take.read_bytes()
    assert not engines.audit(script, take)
    assert engines.audit("We need to buy a new television for the living room.", take)
    assert take.read_bytes() == original


def _read(path):
    with wave.open(str(path)) as wav:
        assert wav.getparams()[:3] == (1, 2, 24000)
        assert 10000 < wav.getnframes() < 24_000 * 30
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        assert np.max(np.abs(samples.astype(np.int32))) > 500
        return samples.tobytes()


@pytest.mark.skipif(
    not engines._mesmer_ready("edwin") or not engines._node(),
    reason="Install Mesmer first",
)
def test_mesmer_voicing_pronunciations_and_recovery(tmp_path):
    path = tmp_path / "take.wav"
    line = "The warm wind was blowing across the harbor."
    results = set()
    for key in engines.MESMER:
        engines.synthesize("mesmer:" + key, line, path)
        results.add(hashlib.sha256(_read(path)).digest())
    assert len(results) == len(engines.MESMER)
    engines.synthesize("mesmer:edwin", line, path)
    neutral = _read(path)
    engines.synthesize("mesmer:edwin", line, path, instruct="urgent")
    assert _read(path) != neutral
    engines.synthesize("mesmer:edwin", line, path, ipa={"warm wind": "/ˈwaɪld ˈwɔtər/"})
    assert _read(path) != neutral
    with pytest.raises(RuntimeError, match="IPA"):
        engines.synthesize("mesmer:edwin", line, path, ipa={"wind": "***"})
    engines.synthesize("mesmer:edwin", line, path)
    assert _read(path) == neutral
    engines.synthesize("mesmer:edwin", "Look for the mother.", path)
    baseline = _read(path)
    engines.synthesize("mesmer:edwin", "Look for the fire.", path, ipa={"fire": "/ˈmʌðər/"})
    assert _read(path) == baseline


@pytest.mark.skipif(os.environ.get("TEST_QWEN") != "1", reason="Set TEST_QWEN=1 with Qwen installed")
def test_vulkan_preset_design_and_clone(tmp_path):
    prompt = "The sea is calm tonight. I can see the lighthouse on the hill."
    sample = tmp_path / "reference.wav"
    output = tmp_path / "voice.wav"
    engines.synthesize("qwen:ryan", prompt, output, instruct="Calm and warm.")
    preset = _read(output)
    engines.design("Mature female with a warm, gentle voice.", prompt, sample)
    assert _read(sample) != preset
    engines.synthesize(
        "library:test",
        "Here comes the boat.",
        output,
        reference=sample,
        transcript=prompt,
    )
    first = _read(output)
    engines.synthesize("library:test", "Look at the moon.", output, reference=sample)
    assert _read(output) != first
