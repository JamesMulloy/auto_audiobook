"""Check the standalone reader, including its file URL behavior in Edge."""

import json
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from studio.export import export_book
from studio.export_audio import RATE, Chapter, Cue
from studio.export_reader import write_reader

UI = Path(__file__).resolve().parents[1] / "ui"
EDGE = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe"


def test_reader_identity_and_long_sections(tmp_path):
    path = tmp_path / "reader.html"
    start = RATE * 60 * 60 * 60
    lines = [Cue({"text": str(i)}, start + i * RATE, start + (i + 1) * RATE) for i in range(161)]
    chapters = [Chapter("Part", start, lines[-1].end, lines)]

    def render():
        write_reader({"title": "Story"}, chapters, Path("book.mp3"), path)
        markup = path.read_text(encoding="utf-8")
        return re.search(r"folio\.reader\.([a-f0-9]+)", markup)[1]

    original = render()
    markup = path.read_text(encoding="utf-8")
    pages = json.loads(re.search(r'type="application/json">(.*?)</script>', markup)[1])
    assert [len(item["lines"]) for item in pages] == [160, 1]
    assert pages[1]["start"] == 216_160_000
    assert render() == original
    lines[-1].segment["text"] = "Another edition"
    assert render() != original


@pytest.mark.skipif(
    not (
        EDGE.is_file()
        and shutil.which("node")
        and shutil.which("ffmpeg")
        and (UI / "node_modules/playwright").is_dir()
    ),
    reason="Requires Edge, Node, UI dependencies and FFmpeg",
)
def test_offline_reader_in_edge(tmp_path):
    clip = tmp_path / "take.wav"
    with wave.open(str(clip), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "none"))
        file.writeframes(bytes(RATE))
    book = {
        "title": "Story #1",
        "author": "<img src=x>",
        "chapters": [
            {
                "title": "Dawn",
                "segments": [
                    {"audio": str(clip), "speaker": "Kit", "text": f"Line {i}"} for i in range(161)
                ],
            },
            {
                "title": "Night",
                "segments": [{"audio": str(clip), "text": "</script><img src=x>Moon"}],
            },
        ],
    }
    folder = tmp_path / "portable"
    export_book(book, folder, ["html"])
    subprocess.run(
        ["node", "-", (folder / "Read along.html").as_uri()],
        input=_CHECK,
        text=True,
        encoding="utf-8",
        cwd=UI,
        timeout=60,
        check=True,
    )


_CHECK = """
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
(async () => {
  const browser = await chromium.launch({channel:'msedge'});
  try {
    const page = await browser.newPage({offline:true, viewport:{width:320, height:568}});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
      if (!request.url().startsWith('file:')) errors.push(request.url());
    });
    page.setDefaultTimeout(5000);
    await page.goto(process.argv[2]);
    await page.waitForFunction(() => document.querySelector('audio').readyState >= 1);
    assert.equal(await page.locator('#lines button').count(), 160);
    assert.equal(await page.evaluate(() => document.body.scrollWidth), 320);
    await page.click('#back');
    await page.click('#ahead');
    await page.selectOption('#rate', {label:'1.5×'});
    const state = () => page.locator('audio').evaluate(a => [a.currentTime, a.playbackRate, a.paused]);
    assert.deepEqual(await state(), [15, 1.5, true]);
    await page.reload();
    await page.waitForSelector('#restart');
    assert.deepEqual(await state(), [15, 1.5, true]);
    await page.click('#restart');
    assert.deepEqual(await state(), [0, 1.5, true]);
    await page.click('#find');
    await page.fill('#query', 'kit');
    await page.press('#query', 'Enter');
    assert.equal(await page.locator('#results button').count(), 20);
    await page.click('#later');
    assert.match(await page.innerText('#matches'), /21–40 of 161/);
    await page.fill('#query', 'MOON');
    await page.press('#query', 'Enter');
    await page.click('#results button');
    assert.equal(await page.innerText('[aria-current]'), '</script><img src=x>Moon');
    assert.equal(await page.locator('img').count(), 0);
    await page.click('#prev');
    assert.match(await page.innerText('[aria-current]'), /Line 160/);
    await page.click('#ahead');
    await page.reload();
    await page.waitForFunction(() => document.querySelector('audio').readyState >= 1);
    assert.deepEqual(await state(), [0, 1.5, true]);
    await page.addInitScript(() => {
      Object.defineProperty(window, 'localStorage', {get() { throw new Error('disabled'); }});
    });
    await page.reload();
    await page.click('#lines button');
    await page.waitForFunction(() => document.querySelector('audio').currentTime > 0);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
