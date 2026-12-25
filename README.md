# Folio Audiobook Studio

A Windows desktop app for making audiobooks. Drop in a book, listen to a sample and save an M4B or MP3. Use one narrator or give each character a voice. The default setup works offline.

![Folio library with a drop zone and a two-chapter sample story](docs/library.png)

## Start on Windows

1. Download or clone the repository into a folder you can keep. Extract the ZIP first.
2. Run **setup.cmd** once. It installs the Python environment, builds the desktop interface, prepares ten local English voices, and creates the **Folio Audiobook Studio** desktop shortcut. Setup downloads portable tools if needed.
3. Open the shortcut or **Folio.cmd**. Select **Try the sample** and **Play sample** to hear the cast. No key, subscription or GPU is required for the default voices.

Folio targets 64-bit Windows 10 and 11 with Microsoft Edge WebView2. See the [setup guide](docs/setup.md) for dependencies, portable files and troubleshooting.

## Make an audiobook by chatting

Connect Folio to [a local MCP client](docs/assistant.md) such as T3 Code or Claude Desktop. Type or dictate a request in your assistant.

> Use Folio to make an audiobook. Let me pick the file, then play two British narrators reading the same passage. Ask me which I prefer before recording an M4B.

Listen to the labeled samples in Folio, tell your assistant which to use, and ask for a full cast or a single narrator. Folio handles recording, shows progress and saves the files on this PC. The assistant can return a link to the result. You can try the entire workflow with Folio’s sample and local voices.

Open **Assistant → Connect a chat app** for this PC’s configuration. Open a book first to copy a prompt for that exact title. For a more hands-on casting session, try this request.

> Ask to read my script. Find the characters with the most dialogue, audition two voices on a line they actually say, and play a short scene with the cast. Save our decisions in the notebook.

For a trusted local client, [unattended mode](docs/assistant.md#unattended-mode) starts Folio in the background. It lets that connection read active books, import files, change speakers and use configured speech providers without Folio prompts. Paid services can charge you automatically.

Try **Assistant → Pronounce names** to compare two readings of an unfamiliar name in the same voice. **Choose a scene** finds short passages for a cast audition. **Check before export** reports missing recordings, unavailable voices and flagged lines without sharing the script.

Folio asks before sharing the script and notebook. Access lasts one hour for that book and connection. Use **Assistant → Stop sharing** to end it sooner. You can make an audiobook without sharing the text in chat.

![Assistant conversation starters and the Stop sharing control for the sample book](docs/assistant.png)

## Optional local models

- Run **Setup narrators.cmd** for Breeze TTS 2 and Fish Audio S2 Pro. Compare the same passage in both engines and save a favorite for new books. Allow about 13 GB. Read the [installation guide and noncommercial model terms](docs/narrators.md).
- Run **Setup Qwen.cmd** to install the three Qwen3-TTS 1.7B models. This adds nine preset voices, voice design from a description, and reference voices. The installer compiles a Vulkan runtime and downloads about 6.5 GB of model weights. Check the [build requirements](docs/voices.md) first.
- Run **Setup speech checks.cmd** to add offline English transcript checks with Whisper. Restart Folio to detect the checker.
- For language model analysis, start Ollama with a downloaded model, or set up a different connection. The built-in parser always makes the initial script.

## Make your first audiobook

1. Drop an EPUB, PDF, Word document, Markdown or text file onto **Library**. You can also select **Paste text**. Choose **Create book**.
2. On **Overview**, choose **One voice** or **Full cast** and press **Play sample**. Use **Compare voices** if you want to hear two narrators without seeing their names.
3. Choose a format and press **Make audiobook**. When it's ready, select **Open folder**. If you stop partway through, repeat this step to resume.

![Book overview with narrator, dialogue, sample playback and file options](docs/overview.png)

To choose a narrator before importing a book, start with **Compare voices** in the library. Pick **A** or **B**, then **Use for new books**. This saves a local voice. Returning characters in a series keep their earlier assignments. **Voice library → Reset narrator** clears your preference.

## Fine-tune the recording

1. Under **Book details and reading style**, use the same series name on import to reuse returning characters’ voices. Folio keeps short passages of prose together for smoother delivery. Turn this off to edit each sentence separately. Scanned PDF pages use local OCR. Check the [import notes](docs/import.md) for unusual documents.
2. **Script** shows the speaking parts and narration. Use **Play sample** for the first six lines. **Review** finds uncertain lines throughout the book. Select a line to read its context, set the speaker, adjust pauses, split at the cursor, or mark a passage as silence. The chapter menu shows the original extracted text.
3. **Analyze** optionally asks a language model to refine the script. Start with the current chapter or flagged lines. The model returns speaker and delivery notes. It cannot replace the manuscript text. Completed batches, manual edits and locked takes are preserved.
4. **Voice cast** lets you listen to individual characters, merge aliases, or use **Recast all** with any configured voice collection. **Voice library** auditions voices with your own sample text. Only use books and recordings you have permission to process.
5. **Pronunciations** saves phonetic spellings and optional IPA. Mesmer approximates IPA. Other engines use the spelling. Apply an entry to one line, character, book, series or the whole library. Captions keep the printed text.
6. **Record chapter** plays the result. Lock good takes before recasting. **Retake** requests new audio for one line. An engine may still return the same sound. Stop a job and repeat the same action to resume from saved work.
7. **Export** offers additional formats, an individual chapter, the destination folder and speech checks. With English checks enabled, suspected differences pause export. Select **Check script**, listen, approve or retake, then export again. Speaker guesses, OCR and transcription can all make mistakes.

### Work through a long book

- Pin active projects in **Library** to keep them at the top of **Recently updated**. Filter chapters in **Overview** to record the first unfinished match, or use **Choose scene** to hear how the cast sounds together.
- Open **Voice cast → Reuse cast** to compare performances with another book. Select the matching roles whose voices, speeds and directions you want to copy. Review the number of takes that will need recording again. Locked takes stay in place.
- **Pronunciations → Find names** shows possible names and acronyms with examples and counts of mentions that lack a rule. Check each suggestion by ear. The finder relies on capitalization and can miss unfamiliar words.
- Use **Export → Check recordings** to find missing or damaged takes and unavailable voices without generating audio. Choose **Open line** to edit a problem, or enter a chapter line number in **Script** and press **Go**.
- In **Script**, use **J** and **K** to move between lines, **Enter** to edit the selected line, **P** to play a take and **/** to search. **Save & next** and **Approve & next** keep you moving through a review queue.
- In **Voice cast**, edit a role and use **Find a line** to compare two voices on the same dialogue. Press **A** or **B** in the blind audition to listen. Trying the winner updates the draft. Select **Save role** to keep it. Changing player speed only changes what you hear while listening.
- In **Notebook**, keep notes on the whole book or a specific character. **Copy notes** copies the visible notes as Markdown. Notes stay out of the spoken script, captions and connected analysis.

![Folio script with individual speakers and playback controls](docs/script.png)

### Use your own models

**Connections** manages language models and voices separately. Mix a signed-in CLI for analysis with local voices, or a locally hosted language model with remote speech. The [connection guide](docs/connections.md) covers the CLI, API key, OpenAI-compatible, Ollama, custom HTTP and local command options.

For [OpenRouter speech](docs/connections.md#openrouter-speech), choose **Connections → Add connection → Generate speech → OpenRouter**. Compare prices per character, pick a model and add voices to your library. Folio shows an estimated cost for the selected text before you record.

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
.venv\Scripts\python.exe tools\test_mcp.py
~~~

Set `$env:TEST_QWEN = '1'` for the optional Qwen tests or `$env:TEST_NARRATORS = '1'` to record and check speech with both Breeze and Fish after installing them together. Playwright uses installed Edge by default. The desktop smoke test opens a hidden window on a background worker in a temporary library. The MCP smoke test exercises both regular and unattended stdio connections with isolated libraries. It checks sharing, reading, notes, local auditions, a cast scene, reconnection, M4B, MP3, a read-along and captions. The tests use local voices and synthetic provider responses.
