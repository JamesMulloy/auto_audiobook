"""Real local audiobook through both MCP protocol generations and an isolated Folio."""

import asyncio
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import httpx
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]


async def call(client, tool, **arguments):
    response = await client.call_tool(tool, arguments)
    assert not response.is_error, response.content
    return response.structured_content


async def finish(client, result):
    async with asyncio.timeout(120):
        while result["state"] == "running":
            assert not result.get("needs_approval"), result
            result = await call(client, "job_status", job_id=result["job_id"], wait_seconds=10)
    assert result["state"] == "done", result
    return result


async def assert_private(client, book):
    assert (await call(client, "describe_book", book=book))["text_access"] is False
    for tool in ("read_passage", "casting_brief", "list_notes"):
        response = await client.call_tool(tool, {"book": book})
        assert response.is_error and "request_book_access" in response.content[0].text, tool


async def sample_passage(client, book, url):
    await assert_private(client, book)
    denied = await client.call_tool("save_note", {"book": book, "title": "Test", "body": "Private"})
    assert denied.is_error and "request_book_access" in denied.content[0].text
    request = await call(client, "request_book_access", book=book)
    assert request["needs_approval"] and request["book"] == book
    await assert_private(client, book)
    job_id = request["job_id"]
    # Only the simulated desktop gets the window key from this test server's launch URL.
    async with httpx.AsyncClient(trust_env=False) as desktop:
        approval = await desktop.post(
            url.join("/api/approval"),
            headers={"x-studio-key": url.fragment},
            json={"id": job_id, "allow": True},
        )
        approval.raise_for_status()
    await finish(client, await call(client, "job_status", job_id=job_id))
    assert (await call(client, "describe_book", book=book))["text_access"] is True

    page = await call(client, "read_passage", book=book, limit=2)
    assert len(page["lines"]) == page["next_offset"] == 2
    assert any("Greyhaven" in line["text"] for line in page["lines"])
    compact = await call(client, "read_passage", book=book, limit=2, compact=True)
    assert compact["next_offset"] == page["next_offset"]
    for line, values in zip(page["lines"], compact["lines"], strict=True):
        assert [line[key] for key in compact["columns"]] == values
    brief = await call(client, "casting_brief", book=book)
    roles = {role["name"]: role for role in brief["roles"]}
    assert {"Nell", "Tomas"} <= roles.keys()
    tomas = roles["Tomas"]
    passage = next(p for p in tomas["passages"] if "Three short flashes" in p["text"])

    note = dict(actor=tomas["actor_id"], title="The signal", body="Count the flashes slowly.")
    saved = await call(client, "save_note", book=book, **note)
    notes = await call(client, "list_notes", book=book, actor=note["actor"])
    [listed] = notes["notes"]
    assert listed["id"] == saved["id"] and note.items() <= listed.items()
    return passage["text"]


async def exercise(home, url):
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "folio_mcp.py")],
        cwd=home,
        env={"AUTOBOOK_HOME": str(home)},
    )
    async with Client(server, mode="legacy") as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
        assert "parts" in tools["set_cast"].input_schema["properties"]
        assert "create_audiobook" in [p.name for p in (await client.list_prompts()).prompts]
        assert not (await call(client, "list_books"))["books"]
        imported = await finish(client, await call(client, "import_book", sample=True))
        book = imported["book"]
        assert (await call(client, "describe_book", book=book))["chapter_count"] == 2
        passage = await sample_passage(client, book, url)
        voices = ["mesmer:maeve", "mesmer:edwin"]
        available = await call(client, "list_voices", query="British")
        assert set(voices) <= {v["id"] for v in available["voices"]}
        preview = await call(
            client, "preview_voices", voices=voices, book=book, speaker="Tomas", text=passage
        )
        clips = await finish(client, preview)
        assert [c["voice"] for c in clips["clips"]] == voices
        for clip in clips["clips"]:
            with wave.open(clip["path"]) as audio:
                assert audio.getnframes() > audio.getframerate()
        cast = await call(
            client,
            "set_cast",
            book=book,
            solo=False,
            parts=[
                dict(speaker="Narrator", voice=voices[0], rate=0.97),
                dict(speaker="Nell", voice="mesmer:bryony"),
                dict(speaker="Tomas", voice=voices[1]),
            ],
        )
        assert cast["cast"][0]["rate"] == 0.97
        await call(client, "set_pronunciation", book=book, word="Greyhaven", spoken_as="Gray hay ven")
        plan = await call(client, "describe_book", book=book, estimate=True)
        assert plan["connected_speech"]["lines"] == 0
        page = await call(client, "read_passage", book=book, offset=2, limit=6)
        assert {"Narrator", "Nell", "Tomas"} <= {line["speaker"] for line in page["lines"]}
        first = page["lines"][0]["id"]
        sample = await call(client, "preview_scene", book=book, first_line=first, count=6)
        scene = (await finish(client, sample))["scene"]
        with wave.open(scene["path"]) as recording:
            assert recording.getnframes() / recording.getframerate() == scene["seconds"] > 1
        assert (await call(client, "describe_book", book=book))["ready"] >= 6
        job = await call(client, "make_audiobook", book=book, formats=["m4b", "mp3", "html", "srt"])

    # The desktop owns the recording even after the initiating MCP process exits.
    async with Client(server) as client:
        await assert_private(client, book)
        result = await finish(client, await call(client, "job_status", job_id=job["job_id"]))
        outputs = [Path(p) for p in result["output"]["files"]]
        assert {".m4b", ".mp3", ".html", ".srt"} <= {p.suffix for p in outputs}
        assert all(p.is_relative_to(home) and p.stat().st_size for p in outputs)
        assert all(p.stat().st_size > 10000 for p in outputs if p.suffix in {".mp3", ".m4b"})
        assert "Greyhaven" in next(p for p in outputs if p.suffix == ".html").read_text(
            encoding="utf-8"
        )
        assert (await call(client, "job_status", job_id=imported["job_id"]))["book"] == book
        print(
            "Verified session-only access, notes, two auditions, a cast scene and both audiobook formats."
        )
        return outputs


def smoke(home):
    home = Path(home).resolve()
    default = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "AutoAudiobook"
    if home == default.resolve() or (home / "library.sqlite3").exists():
        raise ValueError("Use an isolated test directory without an existing library.")
    with subprocess.Popen(
        [sys.executable, str(ROOT / "folio.py"), "--test-server"],
        env={**os.environ, "AUTOBOOK_HOME": str(home)},
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as app:
        try:
            url = httpx.URL(app.stdout.readline().decode().strip())
            assert url.scheme == "http" and url.host == "127.0.0.1" and url.port and url.fragment
            return asyncio.run(exercise(home, url))
        finally:
            app.terminate()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        smoke(Path(home))
