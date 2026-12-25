"""Real local audiobook through both MCP protocol generations and an isolated Folio."""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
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
    for tool in (
        "read_passage",
        "casting_brief",
        "list_notes",
        "find_pronunciations",
        "suggest_scenes",
    ):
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
    terms = await call(client, "find_pronunciations", book=book)
    assert any(t["word"] == "Greyhaven" and "Greyhaven" in t["example"] for t in terms["terms"])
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
        assert "line" in tools["read_passage"].input_schema["properties"]
        assert "create_audiobook" in [p.name for p in (await client.list_prompts()).prompts]
        assert not (await call(client, "list_books"))["books"]
        imported = await finish(client, await call(client, "import_book", sample=True))
        book = imported["book"]
        info = await call(client, "describe_book", book=book)
        assert info["chapter_count"] == 2
        before = await call(client, "check_recordings", book=book)
        assert before["unrecorded"] == before["total"] == info["total"] > 0
        assert before["ready"] == before["damaged"] == 0
        assert "Greyhaven" not in str(before) and "Three short flashes" not in str(before)
        assert all("text" not in issue for issue in before["issues"])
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
        spellings = ["Gray hay ven", "Gree hav en"]
        trial = await call(
            client,
            "preview_pronunciations",
            book=book,
            word="Greyhaven",
            text="At last, we reached Greyhaven.",
            spellings=spellings,
        )
        samples = (await finish(client, trial))["clips"]
        assert [s["spoken_as"] for s in samples] == spellings
        assert len({s["path"] for s in samples}) == 2
        assert all(Path(s["path"]).stat().st_size > 1000 for s in samples)
        assert any(
            t["word"] == "Greyhaven"
            for t in (await call(client, "find_pronunciations", book=book))["terms"]
        )
        await call(client, "set_pronunciation", book=book, word="Greyhaven", spoken_as="Gray hay ven")
        terms = await call(client, "find_pronunciations", book=book)
        assert all(t["word"] != "Greyhaven" for t in terms["terms"])
        plan = await call(client, "describe_book", book=book, estimate=True)
        assert plan["connected_speech"]["lines"] == 0
        chapter = plan["chapters"][0]
        check = await call(client, "check_recordings", book=book, chapter=chapter["id"])
        assert not check["blocked"] and check["unrecorded"] == check["total"] == chapter["total"]
        suggestions = await call(client, "suggest_scenes", book=book, chapter=chapter["id"])
        pick = suggestions["scenes"][0]
        assert pick["chapter"] == chapter["id"]
        assert {"Narrator", "Nell", "Tomas"} <= set(pick["speakers"])
        page = await call(client, "read_passage", book=book, chapter=chapter["id"])
        start = [line["id"] for line in page["lines"]].index(pick["first_line"])
        selected = page["lines"][start : start + pick["count"]]
        assert len(selected) == pick["count"]
        assert {line["speaker"] for line in selected} == set(pick["speakers"])
        sample = await call(
            client, "preview_scene", book=book, first_line=pick["first_line"], count=pick["count"]
        )
        scene = (await finish(client, sample))["scene"]
        with wave.open(scene["path"]) as recording:
            assert recording.getnframes() / recording.getframerate() == scene["seconds"] > 1
        assert (await call(client, "describe_book", book=book))["ready"] >= pick["count"]
        job = await call(client, "make_audiobook", book=book, formats=["m4b", "mp3", "html", "srt"])

    # The desktop owns the recording even after the initiating MCP process exits.
    async with Client(server) as client:
        await assert_private(client, book)
        result = await finish(client, await call(client, "job_status", job_id=job["job_id"]))
        after = await call(client, "check_recordings", book=book)
        assert after["ready"] == after["total"] == before["total"]
        assert after["unrecorded"] == after["damaged"] == 0 and not after["blocked"]
        outputs = [Path(p) for p in result["output"]["files"]]
        assert {".m4b", ".mp3", ".html", ".srt"} <= {p.suffix for p in outputs}
        assert all(p.is_relative_to(home) and p.stat().st_size for p in outputs)
        assert all(p.stat().st_size > 10000 for p in outputs if p.suffix in {".mp3", ".m4b"})
        assert "Greyhaven" in next(p for p in outputs if p.suffix == ".html").read_text(
            encoding="utf-8"
        )
        assert (await call(client, "job_status", job_id=imported["job_id"]))["book"] == book
        print(
            "Verified session-only access, notes, pronunciation suggestions, two auditions, "
            "a suggested cast scene, recording checks and both audiobook formats."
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


async def unattended_session(home):
    server = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "folio_mcp.py"), "--unattended"],
        cwd=home,
        env={"AUTOBOOK_HOME": str(home)},
    )
    source = home / "A short story.txt"
    source.write_text(
        "The moon rose over the harbour.\n\nThe ferry carried one passenger.", encoding="utf-8"
    )
    async with Client(server) as client:
        assert "without desktop prompts" in client.instructions
        assert not (await call(client, "list_books"))["books"]
        result = await finish(client, await call(client, "import_book", file_path=str(source)))
        book = result["book"]
        assert (await call(client, "describe_book", book=book))["text_access"]
        page = await call(client, "read_passage", book=book)
        assert any("harbour" in row["text"] for row in page["lines"])
        await call(client, "save_note", book=book, title="Direction", body="Warm and measured.")
        await call(
            client,
            "set_cast",
            book=book,
            solo=True,
            parts=[dict(speaker="Narrator", voice="mesmer:maeve")],
        )
        result = await finish(client, await call(client, "make_audiobook", book=book))
        output = next(Path(p) for p in result["output"]["files"] if p.endswith(".m4b"))
        assert output.is_relative_to(home) and output.stat().st_size > 10000
    async with Client(server) as client:
        assert (await call(client, "list_notes", book=book))["notes"][0]["title"] == "Direction"
        assert str(output) in (await call(client, "describe_book", book=book))["latest_export"]["files"]


def unattended_smoke():
    """Use the real background host with a shorter idle timeout and a temporary library."""
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder).resolve()
        with subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import folio; folio.BACKGROUND_IDLE = 10; folio.main()",
                "--background",
            ],
            cwd=ROOT,
            env={**os.environ, "AUTOBOOK_HOME": str(home)},
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as worker:
            try:
                deadline = time.monotonic() + 15
                while not (home / "unattended.session").exists():
                    assert worker.poll() is None and time.monotonic() < deadline, "Worker did not start"
                    time.sleep(0.1)
                asyncio.run(unattended_session(home))
                assert worker.wait(timeout=20) == 0
                assert not (home / "unattended.session").exists()
                assert not (home / "assistant.session").exists()
            finally:
                if worker.poll() is None:
                    worker.terminate()
    print(
        "Verified windowless local file import, immediate reading, recording, reconnect and idle exit."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        smoke(Path(home))
    unattended_smoke()
