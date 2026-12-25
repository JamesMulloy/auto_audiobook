"""Install the optional Breeze and Fish Audio Windows x64 narrators."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PureWindowsPath

if __package__:
    from .setup_voices import ROOT, download
else:
    from setup_voices import ROOT, download

BREEZE = (
    "https://huggingface.co/HoppouAI/Breeze-TTS-2.cpp/resolve/e4fae6493ffb8bbeacc402d1b36f18dfa18fc8d5"
)
FISH = "https://huggingface.co/ggml-org/s2-pro-GGUF/resolve/9328989ae2daa49da5ae2da76d63c75a06f26c25"


def install_runtime(archive: Path, required: set[str]):
    """Stage verified release files together, flattening the Breeze ZIP's version folder."""
    destination = archive.parent / "bin"
    with tempfile.TemporaryDirectory(dir=archive.parent) as staging:
        folder = Path(staging)
        files = {}
        seen = set()
        with zipfile.ZipFile(archive) as bundle:
            for item in bundle.infolist():
                member = PureWindowsPath(item.filename)
                name = member.name
                if item.is_dir() or not (
                    name in required or name.endswith(".dll") or name.startswith("LICENSE")
                ):
                    continue
                if member.anchor or ".." in member.parts or ":" in name or name.casefold() in seen:
                    raise RuntimeError(f"Unexpected file in {archive.name}: {item.filename}")
                seen.add(name.casefold())
                files[name] = folder / name
                with bundle.open(item) as source, files[name].open("xb") as target:
                    shutil.copyfileobj(source, target)
        missing = required - files.keys()
        if missing:
            raise RuntimeError(f"Missing files in {archive.name}: {', '.join(sorted(missing))}")
        destination.mkdir(exist_ok=True)
        for name, path in files.items():
            path.replace(destination / name)


def install_breeze():
    folder = ROOT / "breeze"
    download(
        "https://huggingface.co/BreezeBlue/Breeze-TTS-2/resolve/"
        "3e28c5151381a722f1d8661b4118c298caa77aa4/LICENSE",
        folder / "LICENSE",
        "f158b88cd51473925e1ce8c39f4c7c9e419304ad71371896c4ff18fa1351dca2",
    )
    (folder / "NOTICE").write_text(
        "Breeze TTS 2 is licensed under the BreezeBlue Research and Non-Commercial License Agreement. "
        "Copyright (c) 2026 RESONIA, INC. All Rights Reserved.\n",
        encoding="utf-8",
    )
    archive = folder / "breeze.zip"
    download(
        "https://github.com/HoppouAI/Breeze-TTS-2.cpp/releases/download/v0.1.7/"
        "breeze-tts-2-v0.1.7-windows-x64-vulkan.zip",
        archive,
        "63fb117e5c6b04e33ac513d6ca80c621d01bdbdebcf7a8486f872d181ae3c88f",
        large=True,
    )
    model = "breeze-tts-2-f16.gguf"
    download(
        f"{BREEZE}/{model}",
        folder / model,
        "db740cd464d75f2635a891586f083c5b466fd63542bebd957fe7890324b04c35",
        large=True,
    )
    install_runtime(
        archive, {"breeze-cli.exe", "breeze-server.exe", "libbreeze.dll", "THIRD_PARTY_NOTICES.txt"}
    )
    print("Breeze TTS 2 is installed.")


def install_fish():
    folder = ROOT / "fish"
    download(
        "https://huggingface.co/fishaudio/s2-pro/resolve/"
        "1de9996b6be38b745688de084d87a5633f714e4e/LICENSE.md",
        folder / "LICENSE.md",
        "aa7d9206e9d710590987a3636934f643529c00cd490323594e6206aaa0c32d80",
    )
    (folder / "Notice.txt").write_text(
        "This model is licensed under the Fish Audio Research License, "
        "Copyright © 39 AI, INC. All Rights Reserved.\n",
        encoding="utf-8",
    )
    archive = folder / "llama-b13708-bin-win-vulkan-x64.zip"
    download(
        f"https://github.com/ggml-org/llama.cpp/releases/download/b13708/{archive.name}",
        archive,
        "0a3da03bb171c3e587044b727765617c1822f0198318dd86b9f4476a761bb680",
        large=True,
    )
    download(
        "https://raw.githubusercontent.com/ggml-org/llama.cpp/b13708/LICENSE",
        folder / "bin/LICENSE-llama.cpp",
        "94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d",
    )
    models = {
        "s2-pro-Q8_0.gguf": "b7dc9183a192b2a0314d938fa7ead37ed8527fd55800d213681a8fdd07be21d6",
        "mmproj-s2-pro-BF16.gguf": "ecb53fd8d0ca3df51b92983bbb5b69da2589a1e30dceb3da02dd5c04f16ab883",
    }
    for filename, digest in models.items():
        download(f"{FISH}/{filename}", folder / filename, digest, large=True)
    install_runtime(
        archive,
        {"llama-server.exe", "llama-tts.exe", "llama-server-impl.dll", "ggml-vulkan.dll", "mtmd.dll"},
    )
    print("Fish Audio S2 Pro is installed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--breeze", action="store_true", help="Breeze TTS 2 F16 (6.4 GB)")
    parser.add_argument("--fish", action="store_true", help="Fish Audio S2 Pro Q8 (6.4 GB)")
    args = parser.parse_args()
    if not (args.breeze or args.fish):
        parser.error("Choose --breeze, --fish or both.")
    if os.name != "nt" or sys.maxsize <= 2**32:
        parser.error("These runtimes require 64-bit Windows.")
    print("For research and noncommercial use. See docs/narrators.md for the model terms.")
    if args.breeze:
        install_breeze()
    if args.fish:
        install_fish()

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from studio import engines, narrators

    print("Preparing local narrator voices...", flush=True)
    try:
        narrators.prepare_voices(breeze=args.breeze, fish=args.fish)
    finally:
        engines.release()


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        sys.exit(f"Narrator setup failed. {exc}\nClose Folio and run setup again to resume.")
