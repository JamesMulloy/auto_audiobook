# Audition local narrators

Run **setup.cmd** once. Close Folio and double-click **Setup narrators.cmd**
to install both engines for your Windows account. Allow about 13 GB for the
downloads and a little extra space for the runtimes. Both engines use
prebuilt Windows x64 programs with Vulkan support. Use a current graphics
driver. After downloading the models, setup generates synthetic narrator
references on your computer. Give it time to finish this step before you
open the app. You don't need to supply voice recordings or an API key.

To install one engine at a time, open PowerShell in the project folder and
run the command for that engine.

| Engine | PowerShell | Download |
| --- | --- | --- |
| Breeze TTS 2, F16 | `& ".\Setup narrators.cmd" --breeze` | 6.4 GB |
| Fish Audio S2 Pro, Q8 | `& ".\Setup narrators.cmd" --fish` | 6.4 GB |

## Hear the difference

1. Open Folio and select **Compare voices** in the library. **Prepare audition** records the same passage twice, matches playback levels when measurable and hides the model names.
2. Press **Play A then B**, or switch between the two players yourself. Listen for unnatural breaths, clipped words or an accent that changes halfway through. **Shuffle again** reuses the recordings.
3. Pick a favorite. Choose **Use for new books** from the library or **Use as narrator** on an open book. **One voice** lets you hear the narrator handle every role while keeping your character assignments for later. Locked recordings stay unchanged.

With both engines installed, **Hollis** and **Marin** each have a single synthetic reference created by Breeze. Compare the same name under both models to hear how delivery changes. A Fish-only installation creates its own voice, **Rowan**. You can also import a recording you have permission to use and supply its exact transcript. The models run locally.

Folio keeps only one large speech engine in memory at once. It groups work by engine within each chapter and reassembles the original script order for playback and export. Opening a model for the first time can take a little longer. The app frees its model memory after five idle minutes.

## Resume setup

If a download stops, run the same command again. Setup resumes partial
downloads, verifies each file against a pinned SHA-256 digest and reuses
verified downloads. Files stay in `%LOCALAPPDATA%\AutoAudiobook\models`
under `breeze` and `fish`. Close Folio before reinstalling so Windows can
replace the runtime files.

## Model terms and sources

Both model licenses cover research and noncommercial uses. Commercial use
requires separate permission from the respective provider. Breeze's terms
also cover audio made with the self-hosted model. Setup saves the model
terms and attribution notices next to the weights.

**Breeze TTS 2** · [BreezeBlue license](https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE)
· [F16 weights](https://huggingface.co/HoppouAI/Breeze-TTS-2.cpp)
· [Breeze-TTS-2.cpp v0.1.7](https://github.com/HoppouAI/Breeze-TTS-2.cpp/releases/tag/v0.1.7)

**Built with Fish Audio** · [Fish Audio Research License](https://huggingface.co/fishaudio/s2-pro/blob/main/LICENSE.md)
· [S2 Pro Q8 weights and speech codec](https://huggingface.co/ggml-org/s2-pro-GGUF)
· [llama.cpp b13708](https://github.com/ggml-org/llama.cpp/releases/tag/b13708)
