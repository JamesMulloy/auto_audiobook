# Local voices

Start with **Compare voices** in the library. Pick two voices, type a paragraph from your book, and press **Prepare audition**. Listen to how each narrator handles a pause, a question or a change of mood. Choose a favorite to see its name and model.

| Engine | What it does | Hardware |
| --- | --- | --- |
| MesmerTools Paradee | Ten English voices, including four British voices. The compact Heart v2g+ model and nine Phonon students share the same pronunciation dictionary. | CPU, Node.js 20+ |
| [Breeze TTS 2](narrators.md) | English and Mandarin narration, voice design and reusable voice references. | Vulkan by default |
| [Fish Audio S2 Pro](narrators.md) | Multilingual narration from a reference clip and transcript. | Vulkan by default |
| Qwen3-TTS CustomVoice | Nine preset speakers with text instructions for delivery. | Vulkan by default |
| Qwen3-TTS VoiceDesign | An original voice from a description and a short audition script. | Vulkan by default |
| Qwen3-TTS Base | New speech conditioned on a saved clip. A matching transcript supplies additional context. | Vulkan by default |

## Get a consistent reading

- Listen to a paragraph before recording the whole book. Short names, isolated punctuation and unusually long sentences need particular attention.
- Lock a take once it sounds right. Repeating a Qwen request with the same seed can produce a slightly different performance on a GPU. The recorded WAV preserves the exact take.
- For a new voice, write a short audition that represents the character's usual delivery. A clean 5–12 second clip with one speaker works well. Use only recordings you have permission to use.
- Enter the exact words of the recorded sample to use a voice with Breeze and Fish. Only the first 25 seconds are kept. Qwen Base can also work without a transcript. A voice inherits its style from the clip.
- For a difficult name, add the written name and a phonetic spelling. Provide IPA for Mesmer if the spelling falls short. Its English sound inventory approximates IPA, including stress marks and common diphthongs. Unsupported symbols produce an error so you can adjust the entry. Qwen uses the phonetic spelling. Neither path alters the printed text.
- With Mesmer, common directions such as “quiet”, “urgent” and “curious” adjust intonation on the nine Phonon voices. Heart uses fixed intonation. These controls are more limited than Qwen's acting instructions.

## Setup on Windows x64

Use the app's Python environment from the project directory. The commands download files once. Speech generation runs offline afterward.

~~~powershell
.\.venv\Scripts\python.exe tools\setup_voices.py --mesmer
.\.venv\Scripts\python.exe tools\setup_voices.py --qwen
~~~

Omit both switches to install everything. Mesmer needs about 47 MB of downloads, Node.js 20 or later and curl. Qwen needs about 6.5 GB for three 1.7B Q8_0 checkpoints and the shared 12 Hz tokenizer. Leave additional space for the native build and generated WAVs. Mono 24 kHz PCM uses about 173 MB per hour.

The Qwen build uses Git, recent Windows tar and curl, and Visual Studio Build Tools with the **Desktop development with C++** workload, Windows SDK and CMake tools. Setup downloads verified Vulkan headers and shader tools into its build folder if a Vulkan SDK is absent. The build uses AVX2. Running requires an up-to-date Vulkan driver and the Microsoft Visual C++ x64 runtime. No separate CUDA or ROCm installation is needed.

The installed files and diagnostic logs live in **%LOCALAPPDATA%\AutoAudiobook\models**. Rerunning the same setup verifies the downloaded assets, skips intact files and resumes partial Qwen downloads. A checksum mismatch stops installation.

## Optional English speech checks

To add an offline transcription check, run the following once with uv installed.

~~~powershell
.\.venv\Scripts\python.exe tools\setup_voices.py --audit
~~~

This installs [Whisper base.en](https://huggingface.co/Systran/faster-whisper-base.en) and [faster-whisper](https://github.com/SYSTRAN/faster-whisper) into a separate Python environment in the models folder. The checker runs on the CPU and uses the recorded WAVs. No audio leaves your computer.

The checker compares each transcript with its script and flags possible missing phrases, extra speech or substantial differences. It ignores minor punctuation and spelling changes. It skips most comparisons for lines under four words because recognition of isolated words and names can be unreliable. Listen to flagged passages before retaking them. Whisper can miss a spoken word or misunderstand unusual names, accents and deliberate pronunciation changes. It never edits the text or recording.

## Reuse a compiled Windows runtime

To avoid a compiler on a second PC, create a local runtime bundle on a trusted machine after setup.

~~~powershell
.\.venv\Scripts\python.exe tools\setup_voices.py --pack-runtime qwen-vulkan.zip
~~~

This creates a new archive containing the runtime DLL, source revision and notices. No models or personal recordings are included. Transfer the file and obtain its printed SHA-256 from the trusted source. Pass the actual digest in place of the placeholder.

~~~powershell
.\.venv\Scripts\python.exe tools\setup_voices.py --qwen --runtime qwen-vulkan.zip --sha256 <expected-digest>
~~~

Only install a trusted bundle. Its DLL runs code on your machine. The installer checks the digest, contents and pinned revision before copying files, then gets the model weights separately.

## Troubleshooting

- **Unavailable voice** — Rerun the corresponding setup command. Check Node with `node --version` for Mesmer.
- **Slow first line** — Qwen loads a model and compiles shaders on first use. Further lines reuse the worker, model and reference features. The app serializes synthesis and releases workers after five minutes idle or before local text analysis.
- **Wrong GPU** — Check the device list at the start of `%LOCALAPPDATA%\AutoAudiobook\models\qwen\worker.log`. For a one-session override, set `$env:AUTO_AUDIOBOOK_DEVICE = 'Vulkan0'` in PowerShell before starting the app. Use the identifier from that log. `CPU` forces CPU computation and can be much slower.
- **A worker stopped** — Retake the affected line. The next request starts a fresh process. If the problem persists, check the engine's `worker.log` and verify that a second application is not using all GPU memory.

## Sources

- [MesmerTools generator and model notes](https://mesmer.tools/free-tools/tts-generator), [Phonon voice notices](https://mesmer.tools/paradee/voices/LICENSES.md) and [Paradee notices](https://mesmer.tools/paradee/v3/LICENSES.md). Models are downloaded directly from MesmerTools with their notices.
- [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) and [Serveurperso's GGUF conversion](https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF).
- [Pinned qwentts.cpp runtime](https://github.com/ServeurpersoCom/qwentts.cpp/tree/f7e9ad57e01b2fb6a3f55785d683e09a19cc0153) and [ggml](https://github.com/ServeurpersoCom/ggml/tree/9b044a1dabb929ba14444fab3fdff5ddebe067ee). The runtime is compiled locally. Its bundle carries both MIT notices.
