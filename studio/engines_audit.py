"""Optional, isolated Whisper checker for the studio's mono WAV takes."""

import json
import os
import sys
import traceback
import wave

import av
import numpy as np

os.environ["HF_HUB_OFFLINE"] = "1"
from faster_whisper import WhisperModel


def transcribe(model, path):
    with wave.open(path, "rb") as take:
        if take.getsampwidth() != 2 or take.getnchannels() != 1 or take.getframerate() != 24000:
            raise ValueError("Speech checks expect the studio's mono 24 kHz WAV recordings.")
        if take.getnframes() > 300 * 24000:
            raise ValueError("Check one recorded line at a time.")
        pcm = np.frombuffer(take.readframes(take.getnframes()), "<i2")
    if not len(pcm) or np.max(np.abs(pcm.astype(np.int32))) < 10:
        return ""
    frame = av.AudioFrame.from_ndarray(pcm.reshape(1, -1), format="s16", layout="mono")
    frame.sample_rate = 24000
    converter = av.AudioResampler(format="flt", layout="mono", rate=16000)
    audio = np.concatenate(
        [item.to_ndarray().ravel() for item in converter.resample(frame) + converter.resample(None)]
    )
    segments, _ = model.transcribe(
        audio,
        language="en",
        beam_size=1,
        temperature=0.0,
        condition_on_previous_text=False,
    )
    return " ".join(segment.text.strip() for segment in segments)


def main():
    model = WhisperModel(
        "model", device="cpu", compute_type="int8", cpu_threads=4, local_files_only=True
    )
    for line in sys.stdin.buffer:
        try:
            result = {"transcript": transcribe(model, json.loads(line)["path"])}
        except (OSError, ValueError, RuntimeError, EOFError, wave.Error) as exc:
            traceback.print_exc()
            result = {"error": str(exc) or "Could not check the recording."}
        print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
