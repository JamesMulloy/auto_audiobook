"""Offline speech adapters. Each persistent worker owns its models and native state."""

from __future__ import annotations

import atexit
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import wave
from contextlib import contextmanager, suppress
from difflib import SequenceMatcher
from pathlib import Path
from threading import Lock, Timer, current_thread
from time import monotonic

from . import fish, narrators

ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "AutoAudiobook" / "models"
MESMER = {
    "edwin": "British · Male",
    "maeve": "British · Female",
    "hugh": "British · Male",
    "bryony": "British · Female",
    "miles": "American · Male",
    "hadley": "American · Female",
    "trevor": "American · Male",
    "everly": "American · Female",
    "wren": "American · Female",
    "heart": "American · Female",
}
QWEN = {
    "ryan": "Male · Energetic, rhythmic",
    "aiden": "Male · Bright, clear",
    "serena": "Female · Soft, warm",
    "vivian": "Female · Bright, crisp",
    "uncle_fu": "Male · Mature, deep",
    "dylan": "Male · Natural, clear",
    "eric": "Male · Slightly husky",
    "ono_anna": "Female · Playful, lively",
    "sohee": "Female · Gentle, expressive",
}
_lock = Lock()
_log = logging.getLogger(__name__)
_IDLE_SECONDS = 300
_idle_timer = None
_last_use = 0


def qwen_ready(mode: str = "base") -> bool:
    folder = ROOT / "qwen"
    return all(
        (folder / name).is_file()
        for name in (
            "qwen.dll",
            "qwen-tokenizer-12hz-Q8_0.gguf",
            f"qwen-talker-1.7b-{mode}-Q8_0.gguf",
        )
    )


def _audit_python():
    return ROOT / "audit/runtime" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def audit_ready() -> bool:
    model = ROOT / "audit/model"
    return _audit_python().is_file() and all(
        (model / name).is_file()
        for name in (
            "config.json",
            "model.bin",
            "tokenizer.json",
            "vocabulary.txt",
        )
    )


def _mesmer_ready(key: str) -> bool:
    model = {
        "heart": "v3/models/v2g_v3.pdn",
        "wren": "voices/default.pdn",
    }.get(key, f"voices/{key}.pdn")
    return (ROOT / "mesmer" / model).exists() and (ROOT / "mesmer/v3/paradee.mjs").exists()


def _node() -> str | None:
    local = ROOT.parent / "bin/node/node.exe"
    return str(local) if local.is_file() else shutil.which("node")


def catalog() -> list[dict]:
    node = bool(_node())
    qwen = qwen_ready("customvoice")
    voices = []
    for engine, items in (("mesmer", MESMER), ("qwen", QWEN)):
        for key, detail in items.items():
            available = qwen if engine == "qwen" else node and _mesmer_ready(key)
            voices.append(
                {
                    "id": f"{engine}:{key}",
                    "name": key.replace("_", " ").title(),
                    "engine": engine,
                    "detail": detail,
                    "available": available,
                }
            )
    return voices + narrators.catalog()


class _Worker:
    def __init__(self, name: str):
        self.name = name
        self.process = None

    def stop(self):
        process, self.process = self.process, None
        if process is None:
            return
        with suppress(BrokenPipeError):
            process.stdin.close()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        process.stdout.close()

    def _start(self):
        folder = ROOT / self.name
        if self.name == "mesmer":
            executable = _node()
            if not executable:
                raise RuntimeError(
                    "Mesmer needs Node.js 20 or newer. Install Node and restart the app."
                )
            worker = Path(__file__).with_name("engines_mesmer.mjs")
        elif self.name == "audit":
            executable = _audit_python()
            worker = Path(__file__).with_name("engines_audit.py")
        else:
            executable = sys.executable
            worker = Path(__file__).with_name(f"engines_{self.name}.py")
        log = folder / "worker.log"
        if log.exists() and log.stat().st_size > 2_000_000:
            log.replace(folder / "worker.previous.log")
        with log.open("ab") as errors:
            self.process = subprocess.Popen(
                [executable, worker.resolve()],
                cwd=folder,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=errors,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )

    def request(self, **request) -> bytes | str:
        if not self.process or self.process.poll() is not None:
            self.stop()
            self._start()
        process = self.process
        timer = Timer(60 if self.name == "mesmer" else 600, process.kill)
        timer.daemon = True
        timer.start()
        try:
            process.stdin.write(json.dumps(request).encode() + b"\n")
            process.stdin.flush()
            header = json.loads(process.stdout.readline(16384))
            if "error" in header:
                raise RuntimeError(header["error"])
            if self.name == "audit":
                return header["transcript"]
            size = header["size"]
            if not 0 < size <= 100_000_000 or size % 2:
                raise ValueError("Unexpected size of audio response")
            data = process.stdout.read(size)
            if len(data) != size:
                raise EOFError("Incomplete voice response")
            return data
        except (OSError, ValueError, KeyError, EOFError) as exc:
            self.stop()
            log = ROOT / self.name / "worker.log"
            _log.exception("Speech worker stopped. Details in %s", log)
            raise RuntimeError(
                f"{self.name.title()} stopped before finishing this line. "
                f"Try again or select another voice. Details in {log}"
            ) from exc
        finally:
            timer.cancel()


_mesmer, _qwen, _audit = _Worker("mesmer"), _Worker("qwen"), _Worker("audit")
_breeze = _Worker("breeze")


def _release_gpu(keep=None):
    # One large voice model at a time. A checker or a CPU voice may coexist with it.
    for backend in (_breeze, fish, _qwen):
        if backend is not keep:
            backend.stop()


def _schedule_release(delay):
    global _idle_timer
    _idle_timer = Timer(delay, _release_if_idle)
    _idle_timer.daemon = True
    _idle_timer.start()


def _release_if_idle():
    global _idle_timer
    with _lock:
        if _idle_timer is not current_thread():
            return
        remaining = _last_use + _IDLE_SECONDS - monotonic()
        if remaining > 0:
            _schedule_release(remaining)
            return
        _idle_timer = None
        _release_gpu()
        _mesmer.stop()
        _audit.stop()


def release():
    """Release model memory when the queue goes idle or before using a local LLM."""
    global _idle_timer
    with _lock:
        if _idle_timer:
            _idle_timer.cancel()
            _idle_timer = None
        _release_gpu()
        _mesmer.stop()
        _audit.stop()


atexit.register(release)


@contextmanager
def _session(worker):
    global _last_use
    with _lock:
        try:
            if worker in (_breeze, fish, _qwen):
                _release_gpu(keep=worker)
            yield
        finally:
            _last_use = monotonic()
            if _idle_timer is None:
                _schedule_release(_IDLE_SECONDS)


def _run(worker, **request):
    with _session(worker):
        return worker.request(**request)


def _fish(text, output, **kwargs):
    with _session(fish):
        fish.synthesize(text, output, **kwargs)


def _write(output: Path, worker: _Worker, **request):
    if not request["text"].strip() or "\x00" in request["text"]:
        raise ValueError("Enter text to speak without null characters.")
    pcm = _run(worker, **request)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output), "wb") as wav:
        wav.setparams((1, 2, 24000, 0, "NONE", ""))
        wav.writeframes(pcm)


def _word_check(text: str, transcript: str) -> str:
    def words(value):
        plain = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore").decode()
        return re.findall(r"[a-z0-9]+", plain.replace("'", ""))

    expected, heard = words(text), words(transcript)
    if not expected:
        return ""
    if not heard:
        return "Whisper heard no words. Check this take for silence."
    if len(expected) < 4:
        return ""  # Short clips and isolated proper nouns are unreliable.
    if len(heard) >= max(len(expected) * 1.5, len(expected) + 5):
        return "Whisper heard extra words. Listen for repeated speech."
    matcher = SequenceMatcher(None, expected, heard, autojunk=False)
    for op, start, end, _, _ in matcher.get_opcodes():
        if op == "delete" and end - start >= 3:
            return (
                "Possible missing words near “" + " ".join(expected[start : min(end, start + 5)]) + "”."
            )
    # Allow word joins and spelling variants common in read-aloud text.
    if (
        matcher.ratio() < 0.65
        and SequenceMatcher(None, "".join(expected), "".join(heard)).ratio() < 0.73
    ):
        return "Whisper heard different wording. Compare this take with the script."
    return ""


def audit(text: str, wav: Path) -> str:
    """Flag likely omissions or repetitions without altering the take or script."""
    if not audit_ready():
        raise RuntimeError("Install English speech checks with tools/setup_voices.py --audit.")
    return _word_check(text, _run(_audit, path=str(Path(wav).resolve())))


def reference_engines() -> list[str]:
    """Installed engines that accept a user-provided sample, even without stock voices."""
    available = []
    if narrators.breeze_ready():
        available.append("breeze")
    if fish.ready():
        available.append("fish")
    if qwen_ready():
        available.append("qwen")
    return available


def synthesize(
    voice_id: str,
    text: str,
    output: Path,
    *,
    reference: Path | None = None,
    transcript: str = "",
    instruct: str = "",
    language: str = "English",
    seed: int = 42,
    ipa: dict[str, str] | None = None,
) -> None:
    engine, _, key = voice_id.partition(":")
    if engine in ("breeze", "fish"):
        if not text.strip() or "\x00" in text:
            raise ValueError("Enter text to speak without null characters.")
        if engine == "breeze" and language.lower() not in (
            "english",
            "en",
            "chinese",
            "mandarin",
            "zh",
            "auto",
        ):
            raise ValueError("Breeze reads English and Mandarin. Choose another voice for this book.")
        if reference is not None:
            if not transcript.strip() or "\x00" in transcript:
                raise ValueError("Breeze and Fish Audio need an exact transcript of the sample.")
            if engine not in reference_engines():
                raise ValueError("Install this voice engine with Setup narrators.cmd.")
            ref, prompt = reference, transcript
        elif key.startswith("library:"):
            raise ValueError("Choose a saved sample from the voice library.")
        else:
            ref, prompt = narrators.reference(engine, key)
        if engine == "fish":
            _fish(text, output, seed=seed, instruct=instruct, reference=ref, transcript=prompt)
        else:
            _write(
                output,
                _breeze,
                text=text,
                seed=seed,
                instruct=instruct,
                reference=str(ref),
                transcript=prompt,
            )
        return
    if reference is None and engine == "mesmer" and key in MESMER:
        if not _mesmer_ready(key):
            raise RuntimeError("Install Mesmer voices with tools/setup_voices.py --mesmer.")
        _write(
            output,
            _mesmer,
            id=key,
            text=text,
            seed=seed,
            ipa=ipa or {},
            instruct=instruct,
        )
        return
    if reference is None and (engine != "qwen" or key not in QWEN):
        raise ValueError(f"Unknown voice '{voice_id}'. Choose a voice from the library.")
    mode = "base" if reference is not None else "customvoice"
    if not qwen_ready(mode):
        raise RuntimeError("Install Qwen voices with tools/setup_voices.py --qwen.")
    _write(
        output,
        _qwen,
        mode=mode,
        id=key,
        text=text,
        language=language,
        seed=seed,
        reference=str(Path(reference).resolve()) if reference else None,
        transcript=transcript,
        instruct=instruct if reference is None else "",
    )


def design(
    description: str,
    text: str,
    output: Path,
    *,
    seed: int = 42,
    language: str = "English",
    engine: str = "qwen",
) -> None:
    if not description.strip():
        raise ValueError("Describe the voice before creating an audition.")
    if engine == "breeze":
        if not narrators.breeze_ready():
            raise RuntimeError("Install Breeze with Setup narrators.cmd.")
        if not text.strip() or "\x00" in text or "\x00" in description:
            raise ValueError("Enter a voice description and script without null characters.")
        _write(output, _breeze, text=text, instruct=description, seed=seed)
        return
    if engine != "qwen":
        raise ValueError("Choose Breeze or Qwen for voice design.")
    if not qwen_ready("voicedesign"):
        raise RuntimeError("Install Qwen VoiceDesign with tools/setup_voices.py --qwen.")
    _write(
        output,
        _qwen,
        mode="voicedesign",
        instruct=description,
        text=text,
        language=language,
        seed=seed,
    )
