"""Fish Audio S2 Pro via the pinned Windows Vulkan build of llama.cpp."""

import base64
import io
import os
import re
import secrets
import subprocess
from pathlib import Path
from queue import Empty, Queue
from threading import Thread

import httpx
import soundfile as sf

_MODEL = "s2-pro-Q8_0.gguf"
_CODEC = "mmproj-s2-pro-BF16.gguf"
_EXE = "bin/llama-server.exe"
_process = None
_client = None


def _folder() -> Path:
    from .engines import ROOT

    return ROOT / "fish"


def ready() -> bool:
    folder = _folder()
    return all((folder / file).is_file() for file in (_MODEL, _CODEC, _EXE, "bin/ggml-vulkan.dll"))


def stop():
    """The shared engine lock serializes syntheses, idle release and app shutdown."""
    global _process, _client
    if _client is not None:
        _client.close()
        _client = None
    if _process is not None:
        if _process.poll() is None:
            _process.kill()
        _process.wait()
        _process = None


def _read_port(stream, port):
    # Build b13708 reports the actual OS-assigned port after the model has loaded.
    # Keep draining its pipe so logging cannot stall a long recording.
    with stream:
        for line in stream:
            match = re.search(rb"listening on http://(?:localhost|127\.0\.0\.1):(\d+)", line)
            if match:
                port.put(int(match[1]))
    port.put(None)


def _server() -> httpx.Client:
    global _process, _client
    if _process is not None and _process.poll() is None and _client is not None:
        return _client
    stop()
    if not ready():
        raise RuntimeError("Install the Fish Audio S2 Pro model and Windows runtime first.")
    folder = _folder()
    device = os.getenv("AUTO_AUDIOBOOK_DEVICE") or "Vulkan0"
    backend = ["--device", device, "--gpu-layers", "all"]
    if device.upper() == "CPU":
        backend = ["--device", "none", "--gpu-layers", "0", "--no-mmproj-offload"]
    key = secrets.token_hex(32)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "PATH", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA"}
    }
    env["LLAMA_API_KEY"] = key
    args = [
        folder / _EXE,
        "--offline",
        "--no-ui",
        "--host",
        "127.0.0.1",
        "--port",
        "0",
        "--log-colors",
        "off",
        "--parallel",
        "1",
        "--ctx-size",
        "4096",
        "--cache-ram",
        "0",
        "--model",
        _MODEL,
        "--mmproj",
        _CODEC,
        *backend,
    ]
    try:
        _process = subprocess.Popen(
            args,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        port = Queue()
        Thread(target=_read_port, args=(_process.stderr, port), daemon=True).start()
        number = port.get(timeout=180)
        if not number or _process.poll() is not None:
            raise RuntimeError(
                "Fish Audio couldn’t load. Check the model files and available GPU memory."
            )
        _client = httpx.Client(
            base_url=f"http://127.0.0.1:{number}",
            headers={"Authorization": f"Bearer {key}"},
            trust_env=False,
            timeout=600,
        )
        return _client
    except (Empty, OSError) as e:
        stop()
        raise RuntimeError(
            "Couldn’t start Fish Audio. Check the Vulkan runtime and model files."
        ) from e
    except Exception:
        stop()
        raise


def synthesize(
    text: str,
    output: Path,
    *,
    reference: Path | None = None,
    transcript: str = "",
    seed: int = 42,
    instruct: str = "",
) -> None:
    """Speak one passage, retaining 44.1 kHz until the studio's shared audio conversion."""
    if not text.strip() or "\x00" in text:
        raise ValueError("Enter text to speak without null characters.")
    direction = instruct.strip().strip("[]")
    prompt = f"[{direction}] {text}" if direction else text
    # A Fish frame spans 2,048 samples. Bound runaway generations while leaving
    # room for pauses and slower readings, including languages without spaces.
    limit = min(3000, 160 + len(text) * 6)
    body = {"input": prompt, "seed": seed, "n_predict": limit, "response_format": "wav"}
    if reference is not None:
        body["speaker_ref_b64"] = base64.b64encode(Path(reference).read_bytes()).decode("ascii")
        body["speaker_ref_text"] = transcript.strip()
    try:
        response = _server().post("/tts", json=body)
        response.raise_for_status()
    except httpx.HTTPError as e:
        stop()
        raise RuntimeError(
            "Fish Audio failed to record. Check the reference or try a shorter passage."
        ) from e
    try:
        info = sf.info(io.BytesIO(response.content))
    except sf.LibsndfileError as e:
        raise RuntimeError("Fish Audio returned an invalid recording. Try a new take.") from e
    if info.samplerate != 44100 or info.channels != 1 or info.frames < 2048:
        raise RuntimeError("Fish Audio returned an empty or invalid take. Try a new recording.")
    if info.frames >= limit * 2048:
        raise RuntimeError("Fish Audio hit its speech limit. Split the line or try a new take.")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(response.content)
