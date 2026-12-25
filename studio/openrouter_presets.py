"""English starters for OpenRouter speech when the public catalog is unavailable."""

FISH_FREE = "fish-audio/s3-pro:free"
QWEN_FLASH = "qwen/qwen-audio-3.1-tts-flash"
VOXTRAL = "mistralai/voxtral-mini-tts-3-1"


def models() -> list[dict]:
    return [
        {
            "id": FISH_FREE,
            "name": "Fish S3 Pro Free",
            # OpenRouter lists no Fish voices. These are public Fish Voice Library IDs.
            "voices": [
                {"id": "9a9cf47702da476aa4629e2506d4a857", "name": "Hannah"},
                {"id": "933563129e564b19a115bedd57b7406a", "name": "Sarah"},
            ],
        },
        {
            "id": QWEN_FLASH,
            "name": "Qwen Audio 3.1 Flash",
            "voices": [
                {"id": "Brian_v3.1", "name": "Brian"},
                {"id": "Abby_v3.1", "name": "Abby"},
            ],
        },
        {
            "id": VOXTRAL,
            "name": "Voxtral Mini TTS 3.1",
            "voices": [
                {"id": "gb_jane_neutral", "name": "Jane"},
                {"id": "en_paul_neutral", "name": "Paul"},
                {"id": "gb_oliver_neutral", "name": "Oliver"},
            ],
        },
    ]
