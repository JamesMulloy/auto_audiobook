"""OpenRouter's public TTS catalog and the capabilities saved with a voice connection."""

from datetime import date
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from . import openrouter_presets
from .speech_pricing import SpeechPrice, price

URL = "https://openrouter.ai/api/v1"
DEFAULT_VOICE = "@provider-default"
PRESETS = {m["id"]: m for m in openrouter_presets.models()}


class SpeechSettings(BaseModel):
    model: str
    format: Literal["mp3", "wav", "flac", "opus", "pcm"] = "mp3"
    instructions: bool = False
    maxCharacters: int | None = Field(default=None, gt=0)
    price: SpeechPrice | None = None
    checked: date | None = None


def voice_label(model, voice):
    if voice == DEFAULT_VOICE:
        return "Provider default"
    preset = _preset(model)
    return next((v["name"] for v in preset.get("voices", []) if v["id"] == voice), voice)


def _preset(model):
    if model.startswith("fish-audio/"):
        return PRESETS[openrouter_presets.FISH_FREE]
    return PRESETS.get(model, {})


def _public_list(route):
    # Catalog browsing must never include a key, manuscript, or voice recording.
    try:
        response = httpx.get(URL + route, timeout=10, trust_env=False)
        response.raise_for_status()
        data = response.json()["data"]
        if isinstance(data, list):
            return {
                item["id"]: item
                for item in data
                if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"]
            }
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        pass
    return {}


def _modality(item, direction, kind):
    return next(
        (m for m in item.get(direction) or [] if isinstance(m, dict) and m.get("type") == kind),
        {},
    )


def _parameters(item):
    return _modality(item, "output_modalities", "speech").get("supported_parameters") or {}


def settings(model, item=None):
    """The catalog advertises formats per model. Keep manual IDs usable without a lookup."""
    item = item or {}
    params = _parameters(item)
    formats = (params.get("response_format") or {}).get("values") or []
    if not formats:
        if model.startswith("google/gemini-"):
            formats = ["wav"]
        elif model.startswith("heygen/"):
            formats = ["pcm"]
    limit = _modality(item, "input_modalities", "text").get("max_characters")
    directed = "instructions" in params
    if not params:
        directed = (
            model.startswith(("fish-audio/", "google/gemini-"))
            or model == openrouter_presets.QWEN_FLASH
        )
    return SpeechSettings(
        model=model,
        format=next((f for f in ("wav", "flac", "mp3", "opus", "pcm") if f in formats), "mp3"),
        instructions=directed,
        maxCharacters=limit if isinstance(limit, int) and limit > 0 else None,
    )


def _voices(model, item, listing):
    params = _parameters(item)
    ids = (params.get("voice") or {}).get("values") or listing.get("supported_voices") or []
    if not isinstance(ids, list):
        ids = []
    starters = _preset(model).get("voices", [])
    voices = {v["id"]: v["name"] for v in starters if not ids or v["id"] in ids}
    for key in ids:
        if isinstance(key, str) and key:
            voices.setdefault(key, key)
    if not voices:
        voices[DEFAULT_VOICE] = "Provider default"
    return [dict(id=key, name=name) for key, name in voices.items()]


def catalog():
    """Join by full ID, retaining :free variants as separate models."""
    speech = _public_list("/audio/speech/models")
    listings = _public_list("/models?output_modalities=speech")
    models = []
    available = speech.keys() | listings.keys() or PRESETS.keys()
    starters = [key for key in PRESETS if key in available]
    for key in starters + sorted(available - PRESETS.keys()):
        item, listing = speech.get(key, {}), listings.get(key, {})
        info = settings(key, item)
        info.price = price(key, listing.get("pricing", {}))
        if info.price is not None:
            info.checked = date.today()
        voices = _voices(key, item, listing)
        name = PRESETS.get(key, {}).get("name") or item.get("name") or listing.get("name") or key
        models.append(dict(id=key, name=name, voices=voices, settings=info))
    warning = ""
    if not speech and not listings:
        warning = "OpenRouter is unavailable. Choose a starter model or enter its ID manually."
    elif not speech:
        warning = "Couldn’t load all voice and format options. Check your model before recording."
    elif not listings:
        warning = "Couldn’t refresh OpenRouter prices."
    return dict(models=models, warning=warning)
