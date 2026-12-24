# Windows setup

Use a writable folder on 64-bit Windows 10 or 11. Keep the checkout together.
Run **setup.cmd** once with an internet connection. Setup builds the interface,
creates a Python 3.12 environment in the project and installs the ten fast
English voices. It works from an ordinary user account.

If you prefer PowerShell, run the following from the project folder.

    powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\tools\bootstrap.ps1

The execution policy option applies only to this process. You can also give
the script an absolute path and run it from another directory.

| Option | Effect |
| --- | --- |
| Default | Build the app and install Mesmer voices |
| -SkipVoices | Build the app and keep existing model files untouched |
| -Qwen | Also build and install Qwen3-TTS with Vulkan support |

Qwen setup needs Git and the Visual Studio C++ Build Tools with CMake for
Windows. Install those first if you want to enable it. Plan for several
gigabytes of model downloads and extra space for compiling the runtime.
See [Voice setup](voices.md) for details.

## What gets installed

Setup uses Windows curl and tar, then looks for uv, a recent Node.js with
npm, FFmpeg and ffprobe. When tools are missing it downloads portable x64
archives, checks their SHA-256 hashes before extraction and keeps the binaries
under %LOCALAPPDATA%\AutoAudiobook\bin. It leaves your system PATH unchanged.
The pinned releases are [uv 0.14.0](https://github.com/astral-sh/uv/releases/tag/0.14.0),
[Node.js 24.24.0 LTS](https://nodejs.org/en/blog/release/v24.24.0) and
[FFmpeg 9.1 Essentials](https://github.com/GyanD/codexffmpeg/releases/tag/9.1).

Python packages go into the project's .venv. The frontend is built inside ui.
Model files stay under %LOCALAPPDATA%\AutoAudiobook\models. Keep the portable
tools in place after setup. Local voices use Node.js and audio exports use
FFmpeg.

## Troubleshooting

- Run setup again to finish an interrupted install. Existing tools and verified
  models can be reused.
- If a checksum fails repeatedly, check the network or update the checkout.
  Leave the hash checks enabled.
- If a different Python already owns .venv, move that folder aside and run
  setup again.
- If a path is too long during installation, use a shorter checkout path and
  keep it there after setup.
