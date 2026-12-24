# Folio Audiobook Studio

A Windows desktop app for making a full-cast audiobook from a manuscript. Import a book, listen to a few lines, change the voices you want, then export a chaptered M4B. The default path works offline after setup.

![Folio library with a drop zone and a two-chapter sample story](docs/library.png)

## Start on Windows

1. Download or clone the repository into a folder you can keep. Extract the ZIP first.
2. Run **setup.cmd** once. It installs the Python environment, builds the desktop interface, prepares ten local English voices, and creates the **Folio Audiobook Studio** desktop shortcut. Setup downloads portable tools if needed.
3. Open the shortcut or **Folio.cmd**. Select **Try the sample** and **Play sample** to hear the cast. No key, subscription or GPU is required for the default voices.

Folio targets 64-bit Windows 10 and 11 with Microsoft Edge WebView2. See the [setup guide](docs/setup.md) for dependencies, portable files and troubleshooting.

### Optional local models

- Run **Setup Qwen.cmd** to install the three Qwen3-TTS 1.7B models. This adds nine preset voices, voice design from a description, and reference voices. The installer compiles a Vulkan runtime and downloads about 6.5 GB of model weights. Check the [build requirements](docs/voices.md) first.
- Run **Setup speech checks.cmd** to add offline English transcript checks with Whisper. Restart Folio to detect the checker.
- For language model analysis, start Ollama with a downloaded model, or set up a different connection. The built-in parser always makes the initial script.

## Make a book

1. **Library** accepts EPUB, PDF, DOCX, TXT, Markdown and pasted text. Use the same series name on import to reuse returning characters’ voices. Scanned PDF pages use local OCR. Check the [import notes](docs/import.md) for unusual documents.
2. **Script** shows the speaking parts and narration. Use **Play sample** for the first six lines. **Review** finds uncertain lines throughout the book. Select a line to read its context, set the speaker, adjust pauses, split at the cursor, or mark a passage as silence. The chapter menu shows the original extracted text.
3. **Analyze** optionally asks a language model to refine the script. Start with the current chapter or flagged lines. The model returns speaker and delivery notes. It cannot replace the manuscript text. Completed batches, manual edits and locked takes are preserved.
4. **Voice cast** lets you listen to individual characters, merge aliases, or use **Recast all** with any configured voice collection. **Voice library** auditions voices with your own sample text. Only use books and recordings you have permission to process.
5. **Pronunciations** saves phonetic spellings and optional IPA. Mesmer approximates IPA. Other engines use the spelling. Apply an entry to one line, character, book, series or the whole library. Captions keep the printed text.
6. **Record chapter** plays the result. Lock good takes before recasting. **Retake** requests new audio for one line. An engine may still return the same sound. Stop a job and repeat the same action to resume from saved work.
7. **Make audiobook** records any missing lines and exports a new folder. Choose **Change** to select where it goes. With English speech checks enabled, suspected differences pause export. Select **Check script**, listen, approve or retake, then export again. Speaker guesses, OCR and transcription can all make mistakes.

![Folio script with individual speakers and playback controls](docs/script.png)

### Use your own models

**Connections** manages language models and voices separately. Mix a signed-in CLI for analysis with local voices, or a locally hosted language model with remote speech. The [connection guide](docs/connections.md) covers the CLI, API key, OpenAI-compatible, Ollama, custom HTTP and local command options.

Imports stay on this machine. Using a connection can send text to that service and consume plan allowances or API credits. Folio asks before a connected run and never falls back to a paid service. Model discovery contacts the endpoint you specify. Use only trusted programs and servers.

### Files and recovery

Folio stores the SQLite library, source files, voice references, cache and default exports in `%LOCALAPPDATA%\AutoAudiobook`. **Connections → Library folder** opens it. Keep the app folder and its virtual environment in place. Close the app before copying the data directory for backup. Saved keys use Windows user encryption and may need re-entry on another PC.

A recording uses about 173 MB per hour before export. Previous takes stay cached, so leave extra space for retakes and alternative formats. **Archive** hides a book without deleting it. To save power and memory, model workers exit after five idle minutes. Keep the PC awake and Folio running during a long render.

The [export guide](docs/export.md) covers M4B, MP3, chapter tracks, WAV, FLAC, SRT, VTT, JSON, CSV and the offline HTML read-along.

## Development

The native host runs a loopback-only FastAPI service on a random port with a fresh session token. WebView2 displays the bundled React interface. SQLite tracks script edits and completed takes. Dedicated workers isolate Node and native speech models. FFmpeg assembles the book without a full-length temporary PCM file.

After setup, run the following from the repository in PowerShell.

~~~powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-dev.txt
.venv\Scripts\python.exe -m ruff check .
.venv\Scripts\python.exe -m pytest -q
Set-Location ui
npm.cmd run build
npm.cmd test
Set-Location ..
.venv\Scripts\python.exe tools\test_desktop.py
~~~

Set `$env:TEST_QWEN = '1'` before pytest to exercise the optional GPU models. Playwright uses installed Edge by default. The desktop smoke test runs a hidden window and a temporary library. Close other Folio windows before running it. The tests do not call paid services.
