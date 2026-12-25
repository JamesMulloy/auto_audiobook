# Make a book with your assistant

Folio works with a chat application that can run a [local MCP server](https://modelcontextprotocol.io/docs/develop/connect-local-servers) on the same Windows PC. Your assistant asks the questions. Folio imports the book, plays samples and makes the recording. Use the chat application's dictation or Windows voice typing to speak your replies.

## Connect once

1. Run **setup.cmd** after installing or updating Folio. Close any older Folio window after its work has finished. Open Folio from the desktop shortcut.
2. Choose **Assistant → Connect a chat app**. Copy the command and argument or the JSON configuration. In T3 Code, ask your assistant to register a local MCP server named **folio** for this project. In other clients, add a local **stdio** server in the client's MCP settings.
3. If you already connected Folio, keep the existing configuration and restart the MCP connection after an update. Open a fresh chat if necessary. Ask “Use Folio to list my local narrators.” You should see names from the voice library.

Use absolute paths under the folder containing **Folio.cmd**. To get the two paths, open PowerShell in that folder and run

~~~powershell
(Resolve-Path .venv\Scripts\python.exe).Path
(Resolve-Path folio_mcp.py).Path
~~~

The first path is the **command**. The second is the **first argument**. Use the console Python executable so the client can exchange messages over standard input and output. No URL, shared token, or extra language model connection in Folio is needed.

For a client with an `mcpServers` configuration, merge this entry with your existing servers and replace both example paths.

~~~json
{
  "mcpServers": {
    "folio": {
      "command": "C:\\Apps\\Folio\\.venv\\Scripts\\python.exe",
      "args": ["C:\\Apps\\Folio\\folio_mcp.py"]
    }
  }
}
~~~

## Unattended mode

For a trusted local chat client, select **Assistant → Connect a chat app → Use unattended mode in the copied configuration** and copy the JSON. For an existing connection, add `--unattended` as a separate argument after the script path and restart the MCP connection.

```json
"args": ["C:\\Apps\\Folio\\folio_mcp.py", "--unattended"]
```

The first tool call starts a windowless worker if Folio is closed. Give the assistant an absolute local path, paste text, use a library book or ask for the sample. The Windows file picker needs an interactive connection. To see progress in the desktop app, open the usual Folio shortcut. It joins the running worker. A worker that stays windowless exits after 15 minutes of inactivity and keeps running during a recording.

> Use Folio to turn the sample into a chaptered M4B. Choose a local cast, fix clear speaker mistakes, record it and give me the file.

**Every chat using this connection** can read active scripts and notebooks, add notes, import supported local files, correct speakers and start recordings without approval in Folio. Your chat service may receive book text. Configured speech providers can receive text and charge you automatically. Locked takes and checks for stale edits still apply. Your chat client may have its own tool permissions.

To restore regular approvals, remove `--unattended` and restart the connection. **Stop sharing** controls the temporary grants of regular connections. It does not disable unattended mode or erase data a client already received.

## Try it

> Use Folio’s sample story. Ask me one question at a time. Let me compare two local narrators and choose voices for Nell and Tomas. Make a chaptered M4B when I’m happy with the cast.

1. Click **A** or **B** in the **Voice samples** bar in Folio. Reply in chat, for example “Use B, about 5% slower. Give Nell a different voice.” You can also let the assistant choose. Auditions leave your cast unchanged.
2. Try “Read ‘All aboard for Greyhaven’ with Gray hay ven and Gree hav en. Let me pick before you save it.” Both clips use the same voice. Listen to A and B, then ask the assistant to save your choice. The printed text and locked takes stay as they were.
3. Ask for the full book or one chapter. M4B keeps chapters in one file. You can also request a single MP3, separate MP3s by chapter, WAV, FLAC, a read-along or captions alongside the audio.
4. Keep Folio open until recording finishes. Ask for progress, tell the assistant to stop, or press **Stop** in Folio. Repeating the export reuses finished takes. The result is a local file. Open it from chat if supported, or use **Open folder** in Folio.

For your own book, say “Let me pick my file in Folio” to open the Windows file picker. You can also give an absolute path, paste text into chat or ask to continue a title in your library. Use the picker for a private manuscript.

![Folio shows the assistant’s A and B voice samples below the open book.](voice-samples.png)

## Cast from the actual book

Open a book and select **Assistant → Cast characters → Copy prompt**. Paste it into chat. Folio includes the selected book’s ID so another edition with the same title won’t get mixed in. You can also say this in your own words.

> Read the first scene and tell me who speaks. Find one quiet line and one urgent line for the lead. Let me compare two local voices, play the scene with our choices, then save a note about the pace.

1. On a regular connection, approve the request for that book in Folio. Unattended connections can read active books immediately. The assistant can page through the editable script, search for a word, find a character’s dialogue or inspect flagged lines with nearby context.
2. Ask for a **casting brief** to rank speaking roles and find representative audition lines. Folio excludes the narrator and reports unresolved dialogue separately. An excerpt can help choose a voice. It may miss a change in the character later in the story.
3. Ask the assistant to suggest scenes and tell you who speaks in each. Pick one for a **scene preview** to hear the chosen voices in sequence with their pauses. A preview uses up to 12 consecutive lines in one chapter, 3,000 spoken characters and five minutes. Choose **Play scene** in Folio. Folio keeps recorded lines for the final export.
4. If a speaker is wrong, ask the assistant to correct it. Regular connections show a batch for review in Folio. Unattended connections apply it directly. Corrections mark the affected lines as manually reviewed and clear their old takes. Locked lines and earlier manual edits stay protected.
5. Ask the assistant to add agreed production notes for the book or a character. Edit or delete them in **Notebook**. In a later chat, ask it to read those notes after access is approved.

![Book access and the casting prompt for a selected book](assistant.png)

## What enters the conversation

At connection time Folio advertises instructions, tool names, descriptions and argument schemas. Tool discovery works with the desktop closed. The chat client decides which descriptions to show the model and how long to keep results. The optional `create_audiobook` prompt gives the assistant a longer workflow.

To see what your installed copy advertises, run this from the Folio folder in PowerShell. It starts a temporary MCP connection, lists the tools and prompts, and exits without opening a book or calling any of the tools.

```powershell
.venv\Scripts\python.exe tools\inspect_mcp.py --tool read_passage
```

Omit `--tool read_passage` to see all definitions and server instructions. Add `--unattended` to inspect that mode or `--output folio-tools.json` to save the results. This shows what Folio offers a client. The client controls how much of that information enters any particular model request.

In the table, approval applies to regular connections. Unattended connections have immediate access to active books.

| Request | Information returned to chat |
| --- | --- |
| Find or describe a book | IDs, titles, cast and voice settings, chapter progress, warnings and export paths. An optional estimate counts remaining connected speech and uses saved prices when available. |
| Audition voices | Labels, voice IDs and local audio paths. Folio can choose a passage on this PC without returning its text. |
| Read a passage after approval | By default, 20 matching script lines with speaker and editing details. A page holds up to 100 lines and 24,000 script characters, including any neighboring lines. The assistant can request more pages until it has read the entire book. |
| Ask for a casting brief after approval | Up to six roles per page with counts, chapter ranges and up to two excerpts per role. |
| Find names after approval | Up to 20 pronunciation candidates per page, each with a count, an example of up to 180 characters and a line ID. |
| Suggest scenes after approval | Up to three excerpts of at most 180 characters each, with speaker names, locations and listening tips. |
| Check recordings | Readiness counts and up to 50 issues, including line IDs, speaker names and reasons. No script text, audio generation or transcription. |
| Read the notebook after approval | Five notes per page, optionally filtered to one role. |
| Record or export | Job IDs, progress, review or approval status and local paths for completed files. |

For a long read, ask the assistant to use `read_passage(compact=true)` and follow `next_offset` until it is null. This sends column names once per page, followed by rows containing chapter number, line number, line ID, speaker and text. Ask which chapters it has actually read. A chat client can summarize or discard earlier pages as its context fills.

For a specific recording issue, the assistant can pass its line ID to `read_passage` with `context=2`. This requests that line and up to two neighboring lines on each side in the same chapter. Reading them requires book access.

## What a regular connection can access

- Use a trusted client. Its model can see your chat, tool inputs and responses including book and chapter titles, character names, cast settings, progress, warnings and file paths. Pasting text shares that text with the chat service. Folio can choose a passage for a voice sample without returning the manuscript to chat.
- **Script and notebook sharing** is optional. Approval covers one book for one running MCP server process for an hour. Other conversations reusing that connection can also read the book and add notes. Each new connection needs approval. An orange dot beside **Assistant** means there are active grants. **Stop sharing** revokes all grants for the selected book. Archiving the book or closing Folio also ends access. Your chat service may keep text it already received.
- These controls apply to Folio’s tools. A chat app with separate permission to read local files may be able to open a book, recording, caption file or export directly.
- The tools can create books, update casts and book pronunciations, and run local recordings. Changing a voice or pronunciation clears affected unlocked takes for re-recording. Earlier export folders stay intact.
- For a path supplied in chat, Folio asks before reading the file. Selecting a file in the Windows picker lets Folio copy it directly. The original stays in place.
- Local speech works offline. A connected speech service may receive text and charge for use. Folio shows a separate approval for each connected audition or recording, with estimates when available. The assistant cannot answer these dialogs, edit connections, retrieve API keys or run arbitrary commands through Folio.

## If the conversation is interrupted

The first tool call starts Folio if needed. Some [Windows process managers](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) close programs started by the client when it exits. For a long recording that must outlive a chat restart, you can launch Folio independently first. The connection’s approval settings still apply.

Ask for the latest task on the same connection or the latest export for your title. A new connection can follow a previous import or export with its job ID. Use the original connection or the desktop to stop a job. The window remembers 32 previous tasks while open. Books, notes, takes and export history persist after a restart. If a request times out, check progress before repeating an import or export. Pending approval expires after ten minutes.

If no tools appear, verify both paths, enable the server for this project and open a fresh chat. If a tool cannot connect, finish any current desktop job, restart Folio and check that both applications run under the same Windows account.

## Integration details

The [Python MCP SDK](https://py.sdk.modelcontextprotocol.io/run/) supplies stdio discovery, validation and structured tool results. The worker uses separate per-launch keys for regular and unattended connections, protected by Windows DPAPI. The mode is chosen at server startup. Tool arguments cannot change it. All recording runs in the same job queue as work started in the window.

- **Library and recording** use `list_books`, `import_book`, `describe_book`, `list_voices`, `preview_voices`, `set_cast`, `set_pronunciation`, `make_audiobook`, `job_status` and `stop_job`. Use `describe_book(estimate=true)` before a connected export. A missing price means the cost is unknown.
- **Pronunciation trials** use `preview_pronunciations` with two to four spoken spellings. The tool uses a supplied sentence or the word alone and leaves the dictionary unchanged. Run `check_recordings` before export to catch blockers. Both work without script access.
- **Book-specific assistance** begins with `describe_book`. If `text_access` is false, call `request_book_access` for an active book. With access, use `read_passage`, `casting_brief`, `suggest_scenes`, `preview_scene`, `find_pronunciations`, `list_notes`, `save_note` and `assign_speakers`. Add a missing character with `create=true` and a voice in a `set_cast` part before correcting speakers. A batch of up to 50 corrections applies together.
