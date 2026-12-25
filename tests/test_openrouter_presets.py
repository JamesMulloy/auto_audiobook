import re
from unittest.mock import Mock

import httpx

from studio import openrouter_speech
from studio.openrouter_presets import FISH_FREE, QWEN_FLASH, models


def test_offline_speech_presets_have_usable_provider_voice_ids():
    fish, qwen, voxtral = models()
    assert fish["id"] == "fish-audio/s3-pro:free"
    assert qwen["id"] == "qwen/qwen-audio-3.1-tts-flash"
    assert voxtral["id"] == "mistralai/voxtral-mini-tts-3-1"
    for model in (fish, qwen, voxtral):
        voices = model["voices"]
        assert voices and all(v["name"] and v["id"] for v in voices)
        assert len({v["id"] for v in voices}) == len(voices)
    assert all(re.fullmatch("[a-f0-9]{32}", v["id"]) for v in fish["voices"])
    assert qwen["voices"][0]["id"] == "Brian_v3.1"
    assert voxtral["voices"][0]["id"] == "gb_jane_neutral"


def response(*entries):
    return httpx.Response(
        200, json={"data": entries}, request=httpx.Request("GET", "https://public.invalid")
    )


def test_public_catalog_joins_exact_ids_and_uses_advertised_options(monkeypatch):
    vendor = "example/narrator"
    speech = response(
        {"id": FISH_FREE},
        {"id": QWEN_FLASH, "output_modalities": None},
        {
            "id": vendor,
            "name": "Example narrator",
            "input_modalities": [{"type": "text", "max_characters": 200}],
            "output_modalities": [
                {
                    "type": "speech",
                    "supported_parameters": {
                        "instructions": {"type": "unknown"},
                        "voice": {"type": "enum", "values": ["a", "b:c", "a"]},
                        "response_format": {"type": "enum", "values": ["pcm", "wav"]},
                    },
                }
            ],
        },
        {"id": "other/unknown"},
    )
    paid = FISH_FREE.removesuffix(":free")
    prices = response(
        {"id": paid, "pricing": {"prompt": "0.000015", "completion": "0"}},
        {"id": vendor, "pricing": {"prompt": "0.000013", "completion": "0"}},
        {"id": FISH_FREE, "pricing": {"prompt": "0", "completion": "0"}},
    )
    fetch = Mock(side_effect=[speech, prices])
    monkeypatch.setattr(httpx, "get", fetch)
    result = openrouter_speech.catalog()
    assert not result["warning"]
    assert [call.args[0] for call in fetch.call_args_list] == [
        "https://openrouter.ai/api/v1/audio/speech/models",
        "https://openrouter.ai/api/v1/models?output_modalities=speech",
    ]
    assert all(call.kwargs.keys() == {"timeout", "trust_env"} for call in fetch.call_args_list)
    catalog = {m["id"]: m for m in result["models"]}
    assert list(catalog)[:2] == [FISH_FREE, QWEN_FLASH]
    assert catalog[FISH_FREE]["settings"].price.basis == "free"
    assert catalog[paid]["settings"].price.basis == "byte"
    assert catalog[paid]["voices"] == catalog[FISH_FREE]["voices"]
    assert catalog["other/unknown"]["settings"].price is None
    assert catalog["other/unknown"]["voices"][0]["id"] == openrouter_speech.DEFAULT_VOICE
    assert [v["id"] for v in catalog[vendor]["voices"]] == ["a", "b:c"]
    info = catalog[vendor]["settings"]
    assert info.format == "wav" and info.instructions and info.maxCharacters == 200
    assert info.price.perCharacter == 0.000013 and info.checked


def test_catalog_failure_keeps_voices_without_guessing_prices(monkeypatch):
    outage = httpx.ConnectError("offline")
    fetch = Mock(side_effect=[response({"id": "new/speech"}), outage, outage, response()])
    monkeypatch.setattr(httpx, "get", fetch)
    partial = openrouter_speech.catalog()
    assert partial["warning"] and partial["models"][0]["id"] == "new/speech"
    assert partial["models"][0]["settings"].price is None
    offline = openrouter_speech.catalog()
    assert offline["warning"]
    assert [m["id"] for m in offline["models"]] == [m["id"] for m in models()]
    assert all(m["voices"] and m["settings"].price is None for m in offline["models"])
