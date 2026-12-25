# Make a book with your assistant

Folio works with a chat application that can run a [local MCP server](https://modelcontextprotocol.io/docs/develop/connect-local-servers) on the same Windows PC. Your assistant asks the questions. Folio imports the book, plays samples and makes the recording. Use the chat application's dictation or Windows voice typing to speak your replies.

## Connect once

1. Run **setup.cmd** after installing or updating Folio. Close any older Folio window after its work has finished. Open Folio from the desktop shortcut.
2. In T3 Code, ask your assistant to register a local MCP server named **folio** for this project using the command and argument below. If it is already registered, skip this step. In other clients, add a local **stdio** server in the client's MCP settings.
3. Start a new chat if necessary. Ask “Use Folio to list my local narrators.” You should see names from the voice library.

Use absolute paths under the folder containing **Folio.cmd**. To get the two paths, open PowerShell in that folder and run

~~~powershell
(Resolve-Path .venv\Scripts\python.exe).Path
(Resolve-Path folio_mcp.py).Path
~~~

The first path is the **command**. The second is its **only argument**. Use the console Python executable so the client can exchange messages over standard input and output. No URL, shared token, or extra language model connection in Folio is needed.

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

## Try it

> Use Folio’s sample story. Ask me one question at a time. Let me compare two local narrators and choose voices for Nell and Tomas. Make a chaptered M4B when I’m happy with the cast.

1. Click **A** or **B** in the **Voice samples** bar in Folio. Reply in chat, for example “Use B, about 5% slower. Give Nell a different voice.” You can also let the assistant choose. Auditions leave your cast unchanged.
2. Ask for a pronunciation, such as “Read Greyhaven as Gray hay ven.” This affects speech and preserves the printed text. Locked takes stay as recorded.
3. Ask for the full book or one chapter. M4B keeps chapters in one file. You can also request a single MP3, separate MP3s by chapter, WAV, FLAC, a read-along or captions alongside the audio.
4. Keep Folio open until recording finishes. Ask for progress, tell the assistant to stop, or press **Stop** in Folio. Repeating the export reuses finished takes. The result is a local file. Open it from chat if supported, or use **Open folder** in Folio.

For your own book, say “Let me pick my file in Folio” to open the Windows file picker. You can also give an absolute path, paste text into chat or ask to continue a title in your library. Use the picker for a private manuscript.

![Folio shows the assistant’s A and B voice samples below the open book.](voice-samples.png)

## What the assistant can access

- Use a trusted client. Its model can see your chat, tool inputs and responses including book and chapter titles, character names, cast settings, progress, warnings and file paths. Pasting text shares that text with the chat service. Folio can choose a passage for a voice sample without returning the manuscript to chat.
- The tools can create books, update casts and book pronunciations, and run local recordings. Changing a voice or pronunciation clears affected unlocked takes for re-recording. Earlier export folders stay intact.
- For a path supplied in chat, Folio asks before reading the file. Selecting a file in the Windows picker lets Folio copy it directly. The original stays in place.
- Local speech works offline. A connected speech service may receive text and charge for use. Folio shows a separate approval for each connected audition or recording, with estimates when available. The assistant cannot answer these dialogs, edit connections, retrieve API keys or run arbitrary commands through Folio.

## If the conversation is interrupted

The first tool call tries to open Folio if needed. For a long book, open Folio yourself before starting so the window belongs to your desktop session. Some [Windows process managers](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects) close programs started by the client when it exits. An independently opened Folio can keep recording across a chat restart.

Ask for the latest task or the latest export for your title. The window remembers 32 previous tasks while open. Books, takes and export history persist after a restart. If a request times out, check progress before repeating an import or export. Pending approval expires after ten minutes.

If no tools appear, verify both paths, enable the server for this project and open a fresh chat. If a tool cannot connect, finish any current desktop job, restart Folio and check that both applications run under the same Windows account.

## Integration details

The [Python MCP SDK](https://py.sdk.modelcontextprotocol.io/run/) supplies stdio discovery, an optional `create_audiobook` prompt, validation and structured tool results. The assistant can call `list_books`, `import_book`, `describe_book`, `list_voices`, `preview_voices`, `set_cast`, `set_pronunciation`, `make_audiobook`, `job_status` and `stop_job`. The app uses a separate, per-launch assistant key protected by Windows DPAPI. Only the desktop holds the approval interface. All recording runs in the same job queue as work started in the window.
