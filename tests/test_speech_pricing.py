"""OpenRouter prices are dollars per individual billing unit, not per million."""

import pytest

from studio.speech_pricing import price


@pytest.mark.parametrize(
    ("model", "prompt", "completion", "basis", "per_million", "detail"),
    [
        ("mistralai/voxtral-mini-tts-3-1", "0.000013", "0", "character", 13, ""),
        ("new/any-voice", 0.00000099, 0, "character", 0.99, ""),
        ("fish-audio/s3-pro:free", "0", "0", "free", 0, "Rate limits"),
        ("fish-audio/s3-pro", "0.000015", "0", "byte", 15, "$15/M UTF-8 bytes"),
        ("bytedance-seed/seed-audio-1-5", "0", "0.0025", "second", 181.81818, "$0.0025/s"),
        ("google/gemini-3.8-flash-tts", "5e-7", "0.000009", "token", 16.48864, "25 audio tokens/s"),
        ("qwen/qwen-audio-3.1-tts-flash", "2.3e-7", "1.87e-6", "token", 1.7575, "12.5 audio tokens/s"),
        ("qwen/qwen-audio-3.1-tts-next", "9.3e-7", "1.87e-6", "token", 1.9325, "$0.93/M text"),
        ("qwen/qwen-audio-3.1-tts-plus", "0.00003", "0", "character", 30, ""),
    ],
)
def test_character_rate(model, prompt, completion, basis, per_million, detail):
    result = price(model, {"prompt": prompt, "completion": completion})
    assert result.basis == basis
    assert result.perCharacter * 1_000_000 == pytest.approx(per_million)
    assert detail in result.note
    if basis in ("second", "token"):
        assert "825 characters/min" in result.note


@pytest.mark.parametrize(
    "pricing",
    [
        None,
        {},
        {"prompt": "0"},
        {"completion": "0"},
        {"prompt": "0", "completion": "0", "request": "0.005"},
        {"prompt": "0", "completion": None},
        {"prompt": False, "completion": "0"},
        {"prompt": "0", "completion": "unknown"},
        {"prompt": "-1", "completion": "0"},
        {"prompt": "nan", "completion": "0"},
        {"prompt": "0", "completion": "Infinity"},
        {"prompt": "0.000003", "completion": "0.000002"},
    ],
)
def test_missing_or_ambiguous_pricing_is_unknown(pricing):
    assert price("new/speech", pricing) is None
