"""Normalize OpenRouter's speech list prices to USD per input character."""

from math import isfinite
from typing import Literal

from pydantic import BaseModel, Field


class SpeechPrice(BaseModel):
    perCharacter: float = Field(ge=0, allow_inf_nan=False)
    basis: Literal["character", "byte", "second", "token", "free"]
    note: str = ""


def price(model_id: str, pricing: dict) -> SpeechPrice | None:
    """The speech catalog reports USD per billing unit without naming that unit."""
    if not isinstance(pricing, dict):
        return None
    try:
        rates = {key: float(value) for key, value in pricing.items()}
        prompt, completion = rates.pop("prompt"), rates.pop("completion")
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
    if (
        any(isinstance(v, bool) for v in pricing.values())
        or any(rates.values())
        or not all(isfinite(v) and v >= 0 for v in (prompt, completion))
    ):
        return None
    if not prompt and not completion:
        return SpeechPrice(perCharacter=0, basis="free", note="Rate limits apply.")

    # Most models bill by character. Fish counts bytes, including multi-byte punctuation.
    if not completion:
        if model_id.startswith("fish-audio/"):
            return SpeechPrice(
                perCharacter=prompt,
                basis="byte",
                note=f"${prompt * 1e6:g}/M UTF-8 bytes. Assumes one byte per character.",
            )
        return SpeechPrice(perCharacter=prompt, basis="character")

    # Budget for English narration at 150 words/min, including spaces and punctuation.
    chars_per_minute = 825
    if not prompt:
        return SpeechPrice(
            perCharacter=completion / (chars_per_minute / 60),
            basis="second",
            note=f"${completion:g}/s of audio. Assumes {chars_per_minute} characters/min.",
        )

    if model_id.startswith("google/gemini-"):
        audio_tokens_per_second = 25
    elif model_id.startswith("qwen/qwen-audio-"):
        audio_tokens_per_second = 12.5
    else:
        return None
    return SpeechPrice(
        perCharacter=prompt / 4 + completion * (audio_tokens_per_second * 60 / chars_per_minute),
        basis="token",
        note=(
            f"${prompt * 1e6:g}/M text tokens and ${completion * 1e6:g}/M audio tokens. "
            f"Assumes 4 characters/token, {audio_tokens_per_second} audio tokens/s "
            f"and {chars_per_minute} characters/min."
        ),
    )
