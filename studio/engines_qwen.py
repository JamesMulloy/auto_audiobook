"""Isolated qwentts.cpp worker. C structures mirror src/qwen.h ABI 6."""

from __future__ import annotations

import ctypes as c
import json
import os
import re
import sys
import traceback
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

STRING, INT, FLOAT, PTR = c.c_char_p, c.c_int, c.c_float, c.c_void_p


class Init(c.Structure):
    _fields_ = [
        ("abi_version", INT),
        ("talker_path", STRING),
        ("codec_path", STRING),
        ("use_fa", c.c_bool),
        ("clamp_fp16", c.c_bool),
        ("max_batch", INT),
        ("codec_chunk_sec", FLOAT),
        ("device", STRING),
    ]


class Params(c.Structure):
    _fields_ = [
        ("abi_version", INT),
        ("text", STRING),
        ("lang", STRING),
        ("instruct", STRING),
        ("speaker", STRING),
        ("ref_audio_24k", PTR),
        ("ref_n_samples", INT),
        ("ref_text", STRING),
        ("seed", c.c_int64),
        ("max_new_tokens", INT),
        ("temperature", FLOAT),
        ("top_k", INT),
        ("top_p", FLOAT),
        ("repetition_penalty", FLOAT),
        ("subtalker_temperature", FLOAT),
        ("subtalker_top_k", INT),
        ("subtalker_top_p", FLOAT),
        ("dump_dir", STRING),
        ("cancel", PTR),
        ("cancel_user_data", PTR),
        ("on_chunk", PTR),
        ("on_chunk_user_data", PTR),
        ("ref_spk_emb", PTR),
        ("ref_spk_dim", INT),
        ("ref_codes", PTR),
        ("ref_T", INT),
    ]


class Audio(c.Structure):
    _fields_ = [
        ("samples", c.POINTER(FLOAT)),
        ("n_samples", INT),
        ("sample_rate", INT),
        ("channels", INT),
    ]


class Reference(c.Structure):
    _fields_ = [
        ("embedding", PTR),
        ("dimension", INT),
        ("codes", PTR),
        ("frames", INT),
        ("codebooks", INT),
    ]


def load_library():
    dll = c.CDLL(str(Path("qwen.dll").resolve()))
    for name, result, *args in (
        ("qt_version", STRING),
        ("qt_init_default_params", None, c.POINTER(Init)),
        ("qt_init", PTR, c.POINTER(Init)),
        ("qt_free", None, PTR),
        ("qt_last_error", STRING),
        ("qt_tts_default_params", None, c.POINTER(Params)),
        ("qt_synthesize", INT, PTR, c.POINTER(Params), c.POINTER(Audio)),
        ("qt_audio_free", None, c.POINTER(Audio)),
        ("qt_extract_voice_ref", INT, PTR, PTR, INT, c.POINTER(Reference)),
        ("qt_voice_ref_free", None, c.POINTER(Reference)),
    ):
        function = getattr(dll, name)
        function.argtypes, function.restype = args, result
    if not dll.qt_version().startswith(b"f7e9ad5 "):
        raise RuntimeError("Unexpected Qwen runtime. Run voice setup again.")
    return dll


def chunks(text: str):
    """Bound context for pasted edits or scripts without word separators."""
    limit = 100 if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", text) else 300
    while len(text) > limit:
        window = text[:limit]
        ends = [m.end() for m in re.finditer(r"[.!?。！？；;…]\s*", window)]
        end = ends[-1] if ends else 0
        if end < limit // 3:
            end = max(window.rfind(" ") + 1, window.rfind("，") + 1)
        if end < limit // 3:
            end = limit
        yield window[:end]
        text = text[end:]
    yield text


class Qwen:
    def __init__(self):
        self.dll = load_library()
        self.models = {}
        self.reference = lru_cache(maxsize=64)(self._extract_reference)

    def model(self, mode):
        if mode != "voicedesign" and "voicedesign" in self.models:
            self.dll.qt_free(self.models.pop("voicedesign"))
        if mode not in self.models:
            if mode not in ("base", "customvoice", "voicedesign"):
                raise ValueError("Unknown Qwen model.")
            # Reuse both performance models across dialogue. Retire the design
            # model when an audition gives way to a production render.
            if len(self.models) >= 2:
                self.dll.qt_free(self.models.pop(next(iter(self.models))))
            init = Init()
            self.dll.qt_init_default_params(c.byref(init))
            init.talker_path = f"qwen-talker-1.7b-{mode}-Q8_0.gguf".encode()
            init.codec_path = b"qwen-tokenizer-12hz-Q8_0.gguf"
            init.device = os.environ.get("AUTO_AUDIOBOOK_DEVICE", "").encode() or None
            handle = self.dll.qt_init(c.byref(init))
            if not handle:
                raise self.error()
            self.models[mode] = handle
        return self.models[mode]

    def error(self):
        return RuntimeError(
            self.dll.qt_last_error().decode("utf-8", "replace") or "Qwen synthesis failed."
        )

    def _extract_reference(self, path, modified):
        # Cache only ordinary arrays. Free native storage immediately.
        with wave.open(str(path), "rb") as clip:
            if (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) != (
                1,
                2,
                24000,
            ):
                raise ValueError("A Qwen reference must be mono 24 kHz 16-bit PCM WAV.")
            if not 4800 <= clip.getnframes() <= 24000 * 30:
                raise ValueError("Choose a reference clip between 0.2 and 30 seconds long.")
            samples = (
                np.frombuffer(clip.readframes(clip.getnframes()), "<i2").astype(np.float32) / 32768
            )
        ref = Reference()
        if self.dll.qt_extract_voice_ref(
            self.model("base"), samples.ctypes.data, len(samples), c.byref(ref)
        ):
            raise self.error()
        try:
            speaker = np.frombuffer(c.string_at(ref.embedding, ref.dimension * 4), np.float32)
            codes = np.frombuffer(c.string_at(ref.codes, ref.frames * ref.codebooks * 4), np.int32)
            return speaker, codes, ref.frames
        finally:
            self.dll.qt_voice_ref_free(c.byref(ref))

    def synth(
        self,
        *,
        mode,
        text,
        language,
        seed,
        instruct="",
        id="",
        reference=None,
        transcript="",
    ):
        model = self.model(mode)
        params, audio = Params(), Audio()
        self.dll.qt_tts_default_params(c.byref(params))
        params.text = text.encode()
        params.lang = language.lower().encode() or b"auto"
        params.instruct = instruct.strip().encode() or None
        params.seed = seed
        # Bound a runaway generation but leave headroom for deliberate pauses.
        params.max_new_tokens = min(1600, 100 + len(text) * 4)
        if mode == "customvoice":
            params.speaker = id.encode()
        elif mode == "base":
            speaker, codes, frames = self.reference(reference, Path(reference).stat().st_mtime_ns)
            params.ref_spk_emb, params.ref_spk_dim = speaker.ctypes.data, len(speaker)
            if transcript.strip():
                params.ref_codes, params.ref_T = codes.ctypes.data, frames
                params.ref_text = transcript.strip().encode()
        if self.dll.qt_synthesize(model, c.byref(params), c.byref(audio)):
            raise self.error()
        try:
            if audio.n_samples >= params.max_new_tokens * 1920:
                raise RuntimeError("Qwen hit its speech limit. Split the line or try a new take.")
            if not audio.samples or audio.sample_rate != 24000 or audio.channels != 1:
                raise RuntimeError("Qwen did not return a valid take. Try a different voice.")
            samples = np.ctypeslib.as_array(audio.samples, shape=(audio.n_samples,))
            peak = np.max(np.abs(samples))
            if not np.isfinite(peak) or peak < 0.0001:
                raise RuntimeError("Qwen produced a silent or invalid take. Try again.")
            return np.rint(samples * (32767 / max(1.0, peak))).astype("<i2").tobytes()
        finally:
            self.dll.qt_audio_free(c.byref(audio))

    def close(self):
        self.reference.cache_clear()
        for handle in self.models.values():
            self.dll.qt_free(handle)
        self.models.clear()


def main():
    qwen = Qwen()
    try:
        for line in sys.stdin.buffer:
            try:
                request = json.loads(line)
                text = request.pop("text")
                pcm = b"".join(
                    qwen.synth(text=piece.strip(), **request) for piece in chunks(text) if piece.strip()
                )
                header = {"size": len(pcm)}
            except (OSError, ValueError, RuntimeError, EOFError, wave.Error) as exc:
                traceback.print_exc()
                header, pcm = (
                    {"error": str(exc) or "Qwen failed to produce speech."},
                    b"",
                )
            sys.stdout.buffer.write(json.dumps(header).encode() + b"\n")
            sys.stdout.buffer.write(pcm)
            sys.stdout.buffer.flush()
    finally:
        qwen.close()


if __name__ == "__main__":
    main()
