"""Install the pinned offline speech backends without touching system settings."""

import argparse
import ctypes
import gzip
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local/share")) / "AutoAudiobook" / "models"
QWEN_SRC = "f7e9ad57e01b2fb6a3f55785d683e09a19cc0153"
QWEN_REV = "b7ee2e8c7459c3bea99da23e3d178125a7d1713c"
QWEN_WEIGHTS = {
    "qwen-tokenizer-12hz-Q8_0.gguf": "1883beeed99348fc35e23dd225e9082f93f6f8c109330a33d935baa8acdbfd94",
    "qwen-talker-1.7b-customvoice-Q8_0.gguf": "cab2cff67a0a557310febe558dc83076b28ed790e491867eb2751759f4cd89fa",
    "qwen-talker-1.7b-base-Q8_0.gguf": "4b9a33a236908dd9435a42f7a396e38038329d053b704342a6413c08544c4fda",
    "qwen-talker-1.7b-voicedesign-Q8_0.gguf": "575610ab1ddcca4dca6bd9a64bcd859d93bbad8764f9cab24e1dbc0c51f62276",
}
WHISPER_REV = "3d3d5dee26484f91867d81cb899cfcf72b96be6c"
WHISPER_FILES = {
    "config.json": "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb",
    "tokenizer.json": "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df",
    "vocabulary.txt": "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf",
    "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
}
# Only required to compile qwentts.cpp on Windows without an installed Vulkan SDK.
MSYS_PACKAGES = {
    "vulkan-headers-1~1.4.370.0-1": "898f750600b76e0315f2a99440c1e2c92fa968635031b371ce29fbe76d64a5d3",
    "vulkan-loader-1~1.4.370.0-1": "da83d84bfc81bc2399eb5e0b7f3db3a83a713f6cd079738dd2e2c3d14a771393",
    "shaderc-2026.5-1": "44a4d187c4bc5040ab69e0750af53acf620ea783b71d67bf7d720d590bbc1979",
    "spirv-headers-2~1.4.370.0-1": "c5659aba47b431a99f17bfa61ff210e90fced07f2d6b48f0315d1690b0100bf3",
}


def verified(path: Path, sha256: str) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == sha256


def download(url: str, target: Path, sha256: str, *, large=False):
    if verified(target, sha256):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {target.name}", flush=True)
    partial = target.with_name(target.name + ".partial")
    flags = ["--continue-at", "-", "--progress-bar"] if large else ["--silent", "--show-error"]
    subprocess.run(
        [
            "curl",
            "--fail",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--retry",
            "3",
            "--connect-timeout",
            "30",
            "--speed-limit",
            "1000",
            "--speed-time",
            "60",
            *flags,
            "-o",
            partial,
            url,
        ],
        check=True,
    )
    if url.endswith(".gz"):
        data = gzip.decompress(partial.read_bytes())
        partial.write_bytes(data)
    if not verified(partial, sha256):
        partial.unlink()
        raise RuntimeError(f"Checksum mismatch for {target.name}. No changes made to this model.")
    partial.replace(target)


def install_mesmer():
    local = ROOT.parent / "bin/node/node.exe"
    node = str(local) if local.is_file() else shutil.which("node")
    if (
        not node
        or int(subprocess.check_output([node, "-p", "process.versions.node.split('.')[0]"])) < 20
    ):
        raise RuntimeError("Mesmer needs Node.js 20 or newer on PATH.")

    def install_asset(row):
        sha256, name = row.split()
        remote = name
        if name.startswith("voices/") and name.endswith(".pdn"):
            remote = f"{name[:-4]}-{sha256[:8]}.pdn.gz"
        download(f"https://mesmer.tools/paradee/{remote}", ROOT / "mesmer" / name, sha256)

    manifest = Path(__file__).with_suffix(".sha256").read_text().splitlines()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(install_asset, manifest))
    print("Mesmer is ready. Installed all ten local voices.", flush=True)


def msvc_environment() -> dict[str, str]:
    if os.name != "nt":
        raise RuntimeError("The Qwen build script currently supports Windows x64 only.")
    installer = Path(os.environ["ProgramFiles(x86)"]) / "Microsoft Visual Studio/Installer"
    vcvars = subprocess.check_output(
        [
            installer / "vswhere.exe",
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-find",
            r"VC\Auxiliary\Build\vcvars64.bat",
        ],
        text=True,
    ).strip()
    if not vcvars:
        raise RuntimeError("Install the Visual Studio C++ Build Tools and C++ CMake tools for Windows.")
    env = dict(os.environ)
    env["PATH"] = str(installer) + os.pathsep + env["PATH"]
    result = subprocess.check_output(f'call "{vcvars}" >nul && set', shell=True, text=True, env=env)
    return {
        k.upper(): v for k, v in (row.split("=", 1) for row in result.splitlines() if "=" in row) if k
    }


def build_qwen(target: Path):
    build = ROOT / "build"
    src = build / "qwentts.cpp"
    build.mkdir(parents=True, exist_ok=True)
    env = msvc_environment()
    if not (src / ".git").exists():
        subprocess.run(["git", "init", src], check=True)
    head = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "HEAD"],
        cwd=src,
        stdout=subprocess.PIPE,
        check=False,
    )
    if head.stdout.decode().strip() != QWEN_SRC:
        subprocess.run(
            [
                "git",
                "fetch",
                "--depth=1",
                "https://github.com/ServeurpersoCom/qwentts.cpp.git",
                QWEN_SRC,
            ],
            cwd=src,
            check=True,
        )
        subprocess.run(["git", "checkout", "--detach", QWEN_SRC], cwd=src, check=True)
    subprocess.run(["git", "submodule", "update", "--init", "--depth=1"], cwd=src, check=True)
    cmake = shutil.which("cmake", path=env["PATH"])
    if not cmake:
        raise RuntimeError(
            "Install the C++ CMake tools for Windows component in Visual Studio Build Tools."
        )
    args = [
        cmake,
        "-S",
        src,
        "-B",
        "native",
        "-G",
        "Ninja",
        "-DGGML_VULKAN=ON",
        "-DGGML_NATIVE=OFF",
        "-DBUILD_SHARED_LIBS=OFF",
        "-DQWEN_SHARED=ON",
        "-DCMAKE_BUILD_TYPE=Release",
    ]
    if "VULKAN_SDK" not in env:
        for package, digest in MSYS_PACKAGES.items():
            name = f"mingw-w64-ucrt-x86_64-{package}-any.pkg.tar.zst"
            download(f"https://repo.msys2.org/mingw/ucrt64/{name}", build / name, digest)
            subprocess.run(["tar", "-xf", name, "ucrt64"], cwd=build, check=True)
        env["VULKAN_SDK"] = str(build / "ucrt64")
        args.append(f"-DVulkan_LIBRARY={build / 'ucrt64/lib/libvulkan-1.dll.a'}")
    subprocess.run(args, cwd=build, check=True, env=env)
    subprocess.run(
        [cmake, "--build", "native", "--target", "qwen", "--parallel", "6"],
        cwd=build,
        check=True,
        env=env,
    )
    runtime = build / "native/qwen.dll"
    dll = ctypes.CDLL(str(runtime))
    dll.qt_version.restype = ctypes.c_char_p
    if not dll.qt_version().startswith(QWEN_SRC[:7].encode()):
        raise RuntimeError("Unexpected qwentts.cpp runtime version.")
    shutil.copyfile(src / "LICENSE", target.parent / "LICENSE-qwentts.txt")
    shutil.copyfile(src / "ggml/LICENSE", target.parent / "LICENSE-ggml.txt")
    shutil.copyfile(runtime, target)


RUNTIME_FILES = ("qwen.dll", "revision", "LICENSE-qwentts.txt", "LICENSE-ggml.txt")


def pack_runtime(archive: Path):
    target = ROOT / "qwen"
    if (target / "revision").read_text() != QWEN_SRC:
        raise RuntimeError("Run setup with --qwen to build the pinned runtime first.")
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as runtime:
        for name in RUNTIME_FILES:
            runtime.write(target / name, name)
    with archive.open("rb") as data:
        print(f"{archive}  SHA-256  {hashlib.file_digest(data, 'sha256').hexdigest()}")


def unpack_runtime(archive: Path, sha256: str, target: Path):
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha256.lower():
            raise RuntimeError("The runtime bundle does not match the supplied SHA-256.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as runtime:
            if sorted(runtime.namelist()) != sorted(RUNTIME_FILES) or any(
                entry.file_size > 100_000_000 for entry in runtime.infolist()
            ):
                raise RuntimeError("Invalid runtime bundle.")
            if runtime.read("revision") != QWEN_SRC.encode():
                raise RuntimeError("The runtime bundle is for a different qwentts.cpp revision.")
            files = {name: runtime.read(name) for name in RUNTIME_FILES}
    for name, data in files.items():
        (target / name).write_bytes(data)


def install_qwen(archive=None, runtime_digest=None):
    target = ROOT / "qwen"
    target.mkdir(parents=True, exist_ok=True)
    runtime = target / "qwen.dll"
    stamp = target / "revision"
    if archive:
        unpack_runtime(archive, runtime_digest, target)
    elif not (runtime.exists() and stamp.exists() and stamp.read_text() == QWEN_SRC):
        build_qwen(runtime)
        stamp.write_text(QWEN_SRC)
    for name, digest in QWEN_WEIGHTS.items():
        url = f"https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/{QWEN_REV}/{name}"
        download(url, target / name, digest, large=True)
    print("Qwen3-TTS is ready. Installed CustomVoice, Base and VoiceDesign.")


def install_audit():
    target = ROOT / "audit"
    target.mkdir(parents=True, exist_ok=True)
    local_uv = ROOT.parent / "bin/uv.exe"
    uv = str(local_uv) if local_uv.is_file() else shutil.which("uv")
    if not uv:
        raise RuntimeError("The optional transcription check needs uv. Run the app setup first.")
    runtime = target / "runtime"
    python = runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        subprocess.run([uv, "venv", "--python", "3.12", runtime], check=True)
    requirements = Path(__file__).with_name("setup_voices_audit.txt")
    subprocess.run(
        [
            uv,
            "pip",
            "install",
            "--python",
            python,
            "--only-binary=:all:",
            "-r",
            requirements,
        ],
        check=True,
    )
    for name, digest in WHISPER_FILES.items():
        url = f"https://huggingface.co/Systran/faster-whisper-base.en/resolve/{WHISPER_REV}/{name}"
        download(url, target / "model" / name, digest, large=name == "model.bin")
    print("Whisper is ready for offline English speech checks.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mesmer", action="store_true", help="Install fast English voices (46 MB)")
    parser.add_argument(
        "--qwen",
        action="store_true",
        help="Build Qwen and install the three Q8 models (6.5 GB)",
    )
    parser.add_argument(
        "--audit",
        action="store_true",
        help="Install optional English transcription checks",
    )
    parser.add_argument(
        "--pack-runtime",
        type=Path,
        metavar="ZIP",
        help="Export only the compiled Windows runtime",
    )
    parser.add_argument(
        "--runtime",
        type=Path,
        metavar="ZIP",
        help="Use a trusted local runtime instead of compiling",
    )
    parser.add_argument("--sha256", help="Expected SHA-256 of the trusted runtime bundle")
    args = parser.parse_args()
    if args.pack_runtime:
        return pack_runtime(args.pack_runtime)
    if bool(args.runtime) != bool(args.sha256):
        parser.error("Provide --runtime and its expected --sha256 together.")
    print(f"Voice folder: {ROOT}", flush=True)
    defaults = not (args.mesmer or args.qwen or args.audit or args.runtime)
    if args.mesmer or defaults:
        install_mesmer()
    if args.qwen or args.runtime or defaults:
        install_qwen(args.runtime, args.sha256)
    if args.audit:
        install_audit()


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        RuntimeError,
        subprocess.CalledProcessError,
        zipfile.BadZipFile,
    ) as exc:
        sys.exit(f"Voice setup failed. {exc}")
