"""Exercise named bookmarks in a temporary offline Edge profile."""

import os
import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from studio.export_audio import RATE, Chapter, Cue
from studio.export_reader import write_reader

UI = Path(__file__).resolve().parents[1] / "ui"
EDGE = Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe"


@pytest.mark.skipif(
    not (EDGE.is_file() and shutil.which("node") and (UI / "node_modules/playwright").is_dir()),
    reason="Requires Edge, Node and UI dependencies",
)
def test_offline_bookmarks(tmp_path):
    clip = tmp_path / "sample.wav"
    with wave.open(str(clip), "wb") as file:
        file.setparams((1, 2, RATE, 0, "NONE", "none"))
        file.writeframes(bytes(30 * RATE * 2))
    reader = tmp_path / "reader.html"
    revised = tmp_path / "revised.html"
    for path, text in [(reader, "Dawn"), (revised, "Daybreak")]:
        chapters = [
            Chapter(text, 0, RATE * 10, [Cue({"text": text}, 0, RATE * 10)]),
            Chapter("Noon", RATE * 10, RATE * 30, [Cue({"text": "Sun"}, RATE * 10, RATE * 30)]),
        ]
        write_reader({"title": "Story"}, chapters, Path(clip.name), path)
    subprocess.run(
        ["node", "-", reader, revised],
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
const {pathToFileURL} = require('node:url');
const fs = require('node:fs');
(async () => {
  const browser = await chromium.launch({channel:'msedge'});
  try {
    const page = await browser.newPage({offline:true, viewport:{width:320, height:568}});
    page.setDefaultTimeout(5000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const open = () => page.getByRole('button', {name:'Bookmarks', exact:true}).click();
    const field = page.getByRole('textbox', {name:/Bookmark at/});
    const list = page.getByRole('list', {name:'Saved bookmarks'});
    const rows = list.getByRole('listitem');
    const close = () => page.keyboard.press('Escape');
    const add = async name => {
      await field.fill(name);
      await field.press('Enter');
    };
    const reader = process.argv[2];
    await page.goto(pathToFileURL(reader).href);
    await page.waitForSelector('#open-marks:enabled');
    await page.locator('audio').evaluate(a => { a.currentTime = 15.75; });
    await open();
    assert.equal(await field.evaluate(el => el === document.activeElement), true);
    assert.equal(await page.innerText('#mark-time'), '0:15');
    await field.fill('   ');
    assert.ok(await page.isDisabled('#add-mark'));
    // Let the recording advance while naming the bookmark.
    await page.locator('audio').evaluate(a => a.play());
    await page.waitForFunction(() => document.querySelector('audio').currentTime > 16);
    await page.locator('audio').evaluate(a => a.pause());
    const name = '</script><img src=x>' + 'x'.repeat(99);
    await add(name);
    assert.equal(await rows.count(), 1);
    assert.ok((await list.textContent()).includes(name));
    assert.equal(await page.locator('img').count(), 0);
    assert.ok(await page.evaluate(() => ['body', '#bookmarks', '#marks'].every(selector => {
      const el = document.querySelector(selector);
      return el.scrollWidth <= el.clientWidth;
    })));
    await close();
    await page.reload();
    await page.click('#restart');
    await open();
    await add('Opening');
    await list.getByRole('button', {name:/^0:15/}).click();
    assert.deepEqual(await page.locator('audio').evaluate(a => [a.currentTime, a.paused]), [15.75, true]);
    assert.equal(await page.innerText('[aria-current]'), 'Sun');
    await open();
    const remove = list.getByRole('button', {name:/Delete Opening/});
    await remove.click();
    assert.equal(await rows.count(), 1);
    await page.getByRole('button', {name:'Undo delete'}).click();
    assert.equal(await rows.count(), 2);
    await remove.click();
    await close();
    await page.reload();
    await open();
    assert.equal(await rows.count(), 1);
    assert.ok((await list.textContent()).includes(name));

    await close();
    await page.evaluate(() => {
      const key = Object.keys(localStorage).find(k => k.endsWith('.bookmarks'));
      const good = JSON.parse(localStorage.getItem(key));
      localStorage.setItem(key, JSON.stringify([
        null, {name:42, time:1}, {name:'Bad', time:-1}, {name:'Past end', time:31}, ...good
      ]));
    });
    await open();
    assert.equal(await rows.count(), 1);
    assert.ok((await list.textContent()).includes(name));

    // A quota failure must keep old and new bookmarks usable for this visit.
    await page.setViewportSize({width:568, height:280});
    await page.evaluate(() => {
      Storage.prototype.setItem = () => { throw new DOMException('Full', 'QuotaExceededError'); };
    });
    await add('Unsaved');
    assert.ok(await page.isVisible('#mark-warning'));
    await close();
    await open();
    assert.equal(await rows.count(), 2);
    await page.locator('audio').evaluate(a => a.play());
    await list.getByRole('button', {name:/^0:15 .*img/}).click();
    assert.equal(await page.locator('audio').evaluate(a => a.paused), false);
    await page.reload();
    await open();
    assert.equal(await rows.count(), 1);
    assert.ok((await list.textContent()).includes(name));
    await close();

    // Replace the edition at the same file URL to rule out isolation by path.
    fs.copyFileSync(process.argv[3], reader);
    await page.reload();
    await open();
    assert.equal(await rows.count(), 0);
    await close();
    await page.addInitScript(() => {
      Object.defineProperty(window, 'localStorage', {get() { throw Error('disabled'); }});
    });
    await page.reload();
    await open();
    assert.ok(await page.isVisible('#mark-warning'));
    await add('Temporary');
    await close();
    await page.click('#ahead');
    await open();
    await list.getByRole('button', {name:/^0:00 Temporary/}).click();
    assert.equal(await page.locator('audio').evaluate(a => a.currentTime), 0);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
