"""Exercise the optional narrator installer without a network or a speech runtime."""

import hashlib
import subprocess
import sys
import zipfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from studio import engines, narrators
from tools import setup_narrators as installer


def test_download_preserves_existing_files_and_resumes_only_verified_data(monkeypatch, tmp_path):
    target = tmp_path / "model.gguf"
    target.write_bytes(b"previous release")
    partial = tmp_path / "model.gguf.partial"
    digest = hashlib.sha256(b"complete").hexdigest()

    def fetch():
        installer.download("https://example.invalid/model.gguf", target, digest, large=True)

    def interrupted(command, *, check):
        assert check and command[command.index("-o") + 1] == partial
        partial.write_bytes(b"comp")
        raise subprocess.CalledProcessError(28, "curl")

    def resume(command, *, check):
        assert check and command[command.index("--continue-at") + 1] == "-"
        with partial.open("ab") as stream:
            stream.write(b"lete")

    monkeypatch.setattr(subprocess, "run", interrupted)
    with pytest.raises(subprocess.CalledProcessError):
        fetch()
    assert partial.read_bytes() == b"comp"
    assert target.read_bytes() == b"previous release"

    monkeypatch.setattr(subprocess, "run", resume)
    partial.write_bytes(b"damaged")
    with pytest.raises(RuntimeError, match="Checksum mismatch"):
        fetch()
    assert not partial.exists()
    assert target.read_bytes() == b"previous release"

    partial.write_bytes(b"comp")
    fetch()
    assert target.read_bytes() == b"complete"
    assert not partial.exists()
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("Downloaded a verified file"))
    fetch()


@pytest.mark.parametrize(
    "bad_member",
    [None, "../unsafe.dll", r"..\unsafe.dll", "/unsafe.dll", "extra/Voice.dll", "voice:stream.dll"],
)
def test_invalid_bundle_leaves_previous_runtime_intact(tmp_path, bad_member):
    archive = tmp_path / "breeze.zip"
    installed = tmp_path / "bin" / "voice.dll"
    installed.parent.mkdir()
    installed.write_bytes(b"original")
    with zipfile.ZipFile(archive, "w") as package:
        package.writestr("release/voice.dll", b"new")
        if bad_member:
            package.writestr("release/server.exe", b"exe")
            package.writestr(bad_member, b"untrusted")
    with pytest.raises(RuntimeError, match="Missing files|Unexpected file"):
        installer.install_runtime(archive, {"voice.dll", "server.exe"})
    assert installed.read_bytes() == b"original"
    assert list(installed.parent.iterdir()) == [installed]
    assert not (tmp_path / "unsafe.dll").exists()


@pytest.mark.parametrize("selected", [("breeze",), ("fish",), ("breeze", "fish")])
def test_setup_installs_selected_engines_and_cleans_up(monkeypatch, tmp_path, selected):
    def download(url, path, digest, *, large=False):
        assert url.startswith("https://") and len(bytes.fromhex(digest)) == 32
        assert large == (path.suffix in {".gguf", ".zip"})
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix != ".zip":
            path.write_text("fixture")
            return
        if path.name == "breeze.zip":
            files = ["breeze-cli.exe", "breeze-server.exe", "libbreeze.dll", "THIRD_PARTY_NOTICES.txt"]
            prefix = "breeze-release/"
        else:
            files = [
                "llama-server.exe",
                "llama-tts.exe",
                "llama-server-impl.dll",
                "ggml-vulkan.dll",
                "mtmd.dll",
            ]
            prefix = ""
        with zipfile.ZipFile(path, "w") as package:
            for name in [*files, "other-tool.exe", "support.dll", "LICENSE"]:
                package.writestr(prefix + name, b"fixture")

    monkeypatch.setattr(installer, "ROOT", tmp_path)
    monkeypatch.setattr(installer, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(installer, "download", download)
    monkeypatch.setattr(engines, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(sys, "argv", ["setup", *("--" + name for name in selected)])
    prepare, release = Mock(), Mock()
    monkeypatch.setattr(narrators, "prepare_voices", prepare)
    monkeypatch.setattr(engines, "release", release)
    installer.main()
    prepare.assert_called_once_with(breeze="breeze" in selected, fish="fish" in selected)
    release.assert_called_once()
    assert narrators.breeze_ready() == ("breeze" in selected)
    assert narrators.fish.ready() == ("fish" in selected)
    assert {p.name for p in tmp_path.iterdir()} == set(selected)
    for engine in selected:
        installed = tmp_path / engine / "bin"
        assert (installed / "support.dll").is_file()
        assert (installed / "LICENSE").is_file()
        assert not (installed / "other-tool.exe").exists()

    prepare.side_effect = RuntimeError("No GPU")
    with pytest.raises(RuntimeError, match="No GPU"):
        installer.main()
    assert release.call_count == 2
