"""Real local audiobook through both MCP protocol generations and an isolated Folio."""

import asyncio
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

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


async def exercise(home):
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
        voices = ["mesmer:maeve", "mesmer:edwin"]
        available = await call(client, "list_voices", query="British")
        assert set(voices) <= {v["id"] for v in available["voices"]}
        clips = await finish(client, await call(client, "preview_voices", voices=voices, book=book))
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
        job = await call(client, "make_audiobook", book=book, formats=["m4b", "mp3"])

    # The desktop owns the recording even after the initiating MCP process exits.
    async with Client(server) as client:
        result = await finish(client, await call(client, "job_status", job_id=job["job_id"]))
        outputs = [Path(p) for p in result["output"]["files"]]
        assert {".m4b", ".mp3"} <= {p.suffix for p in outputs}
        assert all(p.is_relative_to(home) and p.stat().st_size > 10000 for p in outputs)
        assert (await call(client, "job_status", job_id=imported["job_id"]))["book"] == book
        print("Recorded two auditions and exported both audiobook formats through MCP.")
        return outputs


def smoke(home):
    with subprocess.Popen(
        [sys.executable, str(ROOT / "folio.py"), "--test-server"],
        env={**os.environ, "AUTOBOOK_HOME": str(home)},
        stdout=subprocess.PIPE,
        creationflags=subprocess.CREATE_NO_WINDOW,
    ) as app:
        try:
            assert app.stdout.readline().startswith(b"http://127.0.0.1:")
            return asyncio.run(exercise(home))
        finally:
            app.terminate()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        smoke(Path(home))
