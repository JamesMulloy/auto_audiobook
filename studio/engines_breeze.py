"""Isolated Breeze TTS 2 worker using the libbreeze v0.1.7 C ABI."""

import ctypes as c
import json
import os
import sys
import traceback
from pathlib import Path

import numpy as np
import soundfile as sf

PCM = c.POINTER(c.c_float)
Callback = c.CFUNCTYPE(c.c_int, PCM, c.c_int, c.c_void_p)


class Request(c.Structure):
    _fields_ = [
        ("text", c.c_char_p),
        ("instruction", c.c_char_p),
        ("ref_text", c.c_char_p),
        ("ref_audio", PCM),
        ("ref_audio_len", c.c_int),
        ("cfg_scale", c.c_float),
        ("seed", c.c_int),
        ("max_new_tokens", c.c_int),
        ("split_chars", c.c_int),
        ("temperature", c.c_float),
        ("top_k", c.c_int),
        ("top_p", c.c_float),
        ("repetition_penalty", c.c_float),
    ]


class Breeze:
    def __init__(self):
        lib = self.lib = c.CDLL(str(Path("bin/libbreeze.dll").resolve()))
        lib.breeze_init.argtypes = [c.c_char_p, c.c_int]
        lib.breeze_init.restype = c.c_void_p
        lib.breeze_free.argtypes = [c.c_void_p]
        lib.breeze_free.restype = None
        lib.breeze_sample_rate.argtypes = [c.c_void_p]
        lib.breeze_sample_rate.restype = c.c_int
        lib.breeze_generate.argtypes = [c.c_void_p, c.POINTER(Request), Callback, c.c_void_p]
        lib.breeze_generate.restype = c.c_int
        lib.breeze_last_error.argtypes = []
        lib.breeze_last_error.restype = c.c_char_p
        device = os.environ.get("AUTO_AUDIOBOOK_DEVICE", "Vulkan0")
        if device.lower().startswith("vulkan") and device[6:].isdigit():
            os.environ.setdefault("GGML_VK_VISIBLE_DEVICES", device[6:])
        self.context = lib.breeze_init(b"breeze-tts-2-f16.gguf", int(device.upper() != "CPU"))
        if not self.context:
            raise self.error()
        if lib.breeze_sample_rate(self.context) != 24000:
            raise RuntimeError("Breeze requires a 24 kHz voice model.")

    def error(self):
        detail = self.lib.breeze_last_error() or b"Check the installed model and available GPU memory."
        return RuntimeError(
            "Breeze could not record this line. " + detail.decode("utf-8", "replace")[:200]
        )

    def synth(self, *, text, instruct="", seed=42, reference=None, transcript=""):
        req = Request(
            text=text.encode(),
            instruction=instruct.strip().encode() or None,
            # Give explicit direction more weight, but keep plain takes close to the sample.
            cfg_scale=1.6 if instruct.strip() else 1.0,
            seed=seed,
            split_chars=360,
        )
        if reference:
            data, rate = sf.read(reference, frames=25 * 24000 + 1, dtype="float32")
            if (
                rate != 24000
                or data.ndim != 1
                or not 24000 <= len(data) <= 25 * 24000
                or not transcript.strip()
            ):
                raise ValueError("Breeze needs a 1–25 second 24 kHz mono reference with a transcript.")
            req.ref_audio, req.ref_audio_len = data.ctypes.data_as(PCM), len(data)
            req.ref_text = transcript.encode()

        chunks = []
        total = 0

        @Callback
        def collect(samples, count, _):
            nonlocal total
            total += count
            if total > 300 * 24000:
                return 1
            chunks.append(c.string_at(samples, count * c.sizeof(c.c_float)))
            return 0

        if self.lib.breeze_generate(self.context, c.byref(req), collect, None):
            raise self.error()
        if total > 300 * 24000:
            raise RuntimeError("Breeze hit its speech limit. Split this passage and try again.")
        audio = np.frombuffer(b"".join(chunks), dtype=np.float32)
        peak = np.max(np.abs(audio), initial=0.0)
        if not np.isfinite(peak) or peak < 0.0001:
            raise RuntimeError("Breeze returned no usable audio. Choose another voice or take.")
        return np.rint(audio * (32767 / max(1.0, peak))).astype("<i2").tobytes()

    def close(self):
        self.lib.breeze_free(self.context)


def main():
    # Keep native progress logs out of the binary response pipe.
    response = os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    model = None
    try:
        for line in sys.stdin.buffer:
            try:
                if model is None:
                    model = Breeze()
                pcm = model.synth(**json.loads(line))
                header = {"size": len(pcm)}
            except (OSError, ValueError, RuntimeError) as exc:
                traceback.print_exc()
                header, pcm = {"error": str(exc) or "Breeze failed to produce speech."}, b""
            response.write(json.dumps(header).encode() + b"\n")
            response.write(pcm)
            response.flush()
    finally:
        response.close()
        if model:
            model.close()


if __name__ == "__main__":
    main()
