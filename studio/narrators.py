"""Synthetic English narrator references shared by Breeze and Fish Audio."""

import tempfile
from pathlib import Path

from . import engines, fish

# Recording a short original paragraph once gives every subsequent line the same
# speaker. Both engines receive the same recording and its exact transcript.
PROMPT = (
    "I remember the first time we walked down to the water. "
    "The air was still, and you could hear the waves breaking beyond the rocks."
)
PROFILES = {
    "hollis": (
        "Warm British storyteller",
        "A mature male British audiobook narrator in his early fifties. "
        "A warm, resonant lower register with a little grain and a gentle, contemporary "
        "southern English accent. Intimate, unhurried and conversational, as if telling "
        "one listener a treasured story. Subtle changes of pace and soft, natural breaths. "
        "Clean studio recording.",
        42,
    ),
    "marin": (
        "Intimate American storyteller",
        "A woman in her late thirties with a neutral American accent. A clear, warm, "
        "low alto with a quietly expressive, lived-in quality. Read literary fiction "
        "to a single listener, with natural phrasing and a hint of curiosity. "
        "Relaxed pace, understated delivery, close studio microphone.",
        73,
    ),
}
FISH_KEY = "rowan"


def breeze_ready():
    folder = engines.ROOT / "breeze"
    return (folder / "breeze-tts-2-f16.gguf").is_file() and (folder / "bin/libbreeze.dll").is_file()


def _path(key):
    return engines.ROOT / "narrators" / f"{key}.wav"


def catalog():
    voices = []
    for engine, ready in (("breeze", breeze_ready()), ("fish", fish.ready())):
        if not ready:
            continue
        for key, (label, _, _) in PROFILES.items():
            if _path(key).is_file():
                voices.append(
                    dict(
                        id=f"{engine}:{key}",
                        name=key.title(),
                        detail=label,
                        engine=engine,
                        available=True,
                    )
                )
        if engine == "fish" and _path(FISH_KEY).is_file():
            voices.append(
                dict(
                    id="fish:" + FISH_KEY,
                    name=FISH_KEY.title(),
                    detail="Original Fish voice",
                    engine=engine,
                    available=True,
                )
            )
    return voices


def reference(engine: str, key: str) -> tuple[Path, str]:
    if key not in PROFILES and not (engine == "fish" and key == FISH_KEY):
        raise ValueError("Unknown narrator. Pick a voice in the voice library.")
    if not _path(key).is_file() or not (breeze_ready() if engine == "breeze" else fish.ready()):
        raise ValueError("This narrator is missing. Run Setup narrators.cmd and reopen Folio.")
    return _path(key), PROMPT


def prepare_voices(*, breeze: bool, fish: bool):
    """Create each voice once on this PC. Never replace a previously cast reference."""
    from .audio import finish

    folder = engines.ROOT / "narrators"
    folder.mkdir(parents=True, exist_ok=True)
    voices = dict(PROFILES) if breeze else {}
    if fish and not (breeze or any(_path(k).is_file() for k in PROFILES)):
        voices[FISH_KEY] = ("Original Fish voice", "", 42)
    for key, (_, instruction, seed) in voices.items():
        target = _path(key)
        if target.is_file():
            continue
        print(f"Recording {key.title()} locally...", flush=True)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            raw = Path(tmp) / "voice.wav"
            if key == FISH_KEY:
                engines._fish(PROMPT, raw, seed=seed)
            else:
                engines._write(raw, engines._breeze, text=PROMPT, instruct=instruction, seed=seed)
            finish(raw, target, clip=True)
