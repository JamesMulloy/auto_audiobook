"""An offline reader that only puts a small section of the book into the DOM."""

import hashlib
import html
import json
from string import Template
from urllib.parse import quote

from .export_audio import ms


def write_reader(book, chapters, mp3, path):
    pages = []
    size = 160
    for chapter in chapters:
        chunks = max(1, (len(chapter.cues) + size - 1) // size)
        for index in range(chunks):
            cues = chapter.cues[index * size : (index + 1) * size]
            title = chapter.title
            if chunks > 1:
                title += f" · {index + 1} of {chunks}"
            pages.append(
                {
                    "title": title,
                    "start": ms(cues[0].start if index else chapter.start),
                    "lines": [
                        [ms(c.start), ms(c.end), c.segment.get("speaker", ""), c.segment["text"]]
                        for c in cues
                    ],
                }
            )
    # Never interpret book text as markup. A literal </script> ends even a JSON block.
    data = json.dumps(pages, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    # Keep editions with different text or timing separate, even under the same title.
    identity = hashlib.sha256(json.dumps([book["title"], book.get("author")]).encode())
    identity.update(data.encode())
    path.write_text(
        _PAGE.substitute(
            key=identity.hexdigest(),
            title=html.escape(book["title"]),
            author=html.escape(book.get("author") or ""),
            audio=quote(mp3.as_posix()),
            data=data,
        ),
        encoding="utf-8",
    )


_PAGE = Template("""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; media-src 'self' file:">
<title>$title · Read along</title>
<style>
:root { color-scheme:light dark; --paper:#fffcf5; --ink:#272d28; --muted:#5f6863; --rule:#dcdcd2; --accent:#1d6653; --glow:#e0efe4 }
@media (prefers-color-scheme:dark) {
  :root { --paper:#171c1a; --ink:#edece4; --muted:#afbdb7; --rule:#3b4742; --accent:#98dfbb; --glow:#253d35 }
}
* { box-sizing:border-box }
body { background:var(--paper); color:var(--ink); font:16px system-ui,sans-serif; margin:0; height:100vh; height:100dvh; display:flex; flex-direction:column }
header, footer { border-bottom:1px solid var(--rule); flex:none }
header { max-height:65dvh; overflow:auto }
.inner, main { width:min(100%,49rem); margin:auto; padding:1rem 1.3rem }
h1 { font:600 clamp(1rem,4vw,1.65rem) Georgia,serif; margin:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
p { margin:.25rem 0 0; color:var(--muted); font-size:.87rem }
#author { overflow:hidden; white-space:nowrap; text-overflow:ellipsis }
audio { display:block; width:100%; height:44px; margin:.65rem 0 }
nav { display:flex; gap:.45rem; flex-wrap:wrap; align-items:center }
button,select,input { color:inherit; background:var(--paper); font:inherit; padding:.46rem .6rem; border:1px solid var(--rule); border-radius:.6rem }
button,select { font-size:.89rem; min-height:40px; cursor:pointer }
nav button { min-width:40px; font-size:1.1rem }
button:disabled { opacity:.35; cursor:default }
button:enabled:hover,button[aria-pressed="true"] { background:var(--glow); color:var(--accent) }
:focus-visible { outline:2px solid var(--accent); outline-offset:2px }
#page { flex:1; min-width:0; width:100% }
#remaining { flex:1; text-align:right; font-size:.84rem; color:var(--muted); font-variant-numeric:tabular-nums }
.transport { margin-bottom:.5rem; display:flex; align-items:center; gap:.45rem }
#resume { display:flex; align-items:center; justify-content:space-between; font-size:.87rem; color:var(--accent); margin-top:.5rem }
#resume[hidden] { display:none }
dialog { width:min(92%,38rem); max-height:85dvh; color:var(--ink); background:var(--paper); border:1px solid var(--rule); border-radius:1rem }
dialog::backdrop { background:#0b171980 }
form, dialog nav { display:flex; align-items:center; gap:.5rem; margin-bottom:.6rem }
input { flex:1; min-width:0 }
#results { display:grid; gap:.4rem }
#results button { text-align:start; overflow-wrap:anywhere; line-height:1.5 }
#matches { flex:1; font-size:.85rem; color:var(--muted) }
#bookmarks[open] { display:flex; flex-direction:column; gap:.65rem }
#bookmarks h2 { margin:0; font:600 1.35rem Georgia,serif }
#bookmarks form { margin:0 }
#bookmarks label { font-size:.9rem; color:var(--accent); font-weight:600 }
.mark-row { display:flex; align-items:center; justify-content:space-between; gap:.5rem }
#marks { list-style:none; padding:.25rem; margin:0 -.25rem; overflow:auto }
#marks:empty { display:none }
#marks li + li { margin-top:.4rem }
#marks button:first-child { flex:1; text-align:start; overflow-wrap:anywhere }
#marks strong { font-variant-numeric:tabular-nums }
#mark-warning { color:var(--ink); background:var(--glow); padding:.5rem; border-radius:.5rem }
#scroll { flex:1; overflow:auto }
main { display:grid; gap:.35rem; padding-block:1.5rem 35vh }
main button { text-align:start; border-color:transparent; font:1.22rem/1.58 Georgia,serif; white-space:pre-wrap; overflow-wrap:anywhere; padding:.7rem 1rem }
main button[aria-current] { border-color:var(--accent); background:var(--glow) }
strong { display:block; font:600 .8rem system-ui,sans-serif; color:var(--accent); margin-bottom:.25rem }
footer { border:0; border-top:1px solid var(--rule) }
footer .inner { display:flex; flex-wrap:wrap; align-items:center; gap:.8rem; color:var(--muted); font-size:.82rem; padding-block:.55rem }
#follow { margin-left:auto }
#error { color:var(--ink); font-weight:600 }
@media(max-width:42rem) {
  footer span { display:none }
  footer .inner { gap:.3rem }
  footer button { flex:auto; padding-inline:.25rem; font-size:.83rem }
}
@media(max-width:34rem) {
  .inner,main { padding-inline:.8rem }
  main button { font-size:1.12rem; padding:.6rem .7rem }
  nav { gap:.3rem }
  nav button,select { padding:.38rem .45rem }
  .inner { padding-block:.6rem }
}
@media(max-height:30rem) {
  h1, #author { display:none }
  audio { margin:0 0 .3rem }
  .inner { padding-block:.3rem }
  #marks { flex:none; overflow:visible }
}
</style>
</head>
<body>
<header>
  <div class="inner">
    <h1>$title</h1>
    <p id="author">$author</p>
    <audio id="audio" aria-label="Audiobook" controls preload="metadata" src="$audio"></audio>
    <p id="error" role="alert" hidden>Keep this page with the Audiobook folder and its MP3 to play the recording.</p>
    <div class="transport">
      <button id="back" aria-label="Back 15 seconds">−15 s</button>
      <button id="ahead" aria-label="Forward 15 seconds">+15 s</button>
      <span id="remaining"></span>
    </div>
    <nav aria-label="Playback">
      <button id="prev" aria-label="Previous section" title="Previous section">←</button>
      <select id="page" aria-label="Chapter and section"></select>
      <button id="next" aria-label="Next section" title="Next section">→</button>
      <select id="rate" aria-label="Playback speed">
        <option>0.5×</option><option>0.75×</option><option selected>1×</option><option>1.25×</option>
        <option>1.5×</option><option>1.75×</option><option>2×</option><option>2.5×</option><option>3×</option>
      </select>
    </nav>
    <div id="resume" hidden><span id="position" role="status"></span>
      <button id="restart">Start over</button>
    </div>
  </div>
</header>
<div id="scroll"><main id="lines" aria-label="Transcript"></main></div>
<footer>
  <div class="inner"><button id="find">Find in book</button>
  <button id="open-marks" aria-haspopup="dialog" disabled>Bookmarks</button>
  <span>Choose a line to play from there.</span>
  <button id="follow" aria-pressed="true">Follow audio</button></div>
</footer>
<dialog id="search" aria-label="Find in book">
  <form>
    <input id="query" type="search" aria-label="Chapter, speaker or text" placeholder="Chapter, speaker or text" autofocus>
    <button>Find</button>
    <button type="button" id="close">Close</button>
  </form>
  <nav aria-label="Search results">
    <span id="matches" role="status"></span>
    <button id="earlier" disabled aria-label="Previous results">←</button>
    <button id="later" disabled aria-label="Next results">→</button>
  </nav>
  <div id="results"></div>
</dialog>
<dialog id="bookmarks" aria-labelledby="mark-heading">
  <div class="mark-row">
    <h2 id="mark-heading">Bookmarks</h2>
    <button id="close-marks">Close</button>
  </div>
  <label for="mark-name">Bookmark at <span id="mark-time"></span></label>
  <form>
    <input id="mark-name" placeholder="Bookmark name" maxlength="120" required autofocus>
    <button id="add-mark" disabled>Add</button>
  </form>
  <p id="mark-warning" role="alert" hidden>Storage unavailable. Changes last only until you leave or reload this page.</p>
  <div class="mark-row">
    <p id="mark-status" role="status"></p>
    <button id="undo-mark" hidden>Undo delete</button>
  </div>
  <ul id="marks" aria-label="Saved bookmarks"></ul>
</dialog>
<script id="book" type="application/json">$data</script>
<script>
"use strict";
const byId = id => document.getElementById(id);
const pages = JSON.parse(byId("book").textContent);
const audio = byId("audio"), page = byId("page"), lines = byId("lines");
const prev = byId("prev"), next = byId("next"), follow = byId("follow");
const rate = byId("rate"), resume = byId("resume");
const key = "folio.reader.$key";
let current = -1, active = null, following = true;
pages.forEach((item, i) => page.add(new Option(item.title, i)));

function clock(seconds) {
  const whole = Math.floor(seconds);
  const hours = Math.floor(whole / 3600);
  const minutes = String(Math.floor(whole / 60) % 60);
  return (hours ? hours + ":" + minutes.padStart(2, "0") : minutes)
    + ":" + String(whole % 60).padStart(2, "0");
}

// Local files may have no storage access. Playback must work either way.
let ready = false, savedAt = 0;
function save() {
  if (!ready || audio.error) return;
  savedAt = audio.currentTime;
  const time = audio.ended || savedAt >= audio.duration ? 0 : savedAt;
  try {
    localStorage.setItem(key, JSON.stringify({time, rate:audio.playbackRate}));
  } catch {}
}
function restore() {
  if (ready) return;
  let saved;
  try { saved = JSON.parse(localStorage.getItem(key)); } catch {}
  if (Number.isFinite(saved?.rate) && saved.rate >= .25 && saved.rate <= 3) {
    audio.playbackRate = saved.rate;
  }
  if (Number.isFinite(saved?.time) && saved.time > 0 && saved.time < audio.duration
      && audio.currentTime === 0 && audio.paused) {
    savedAt = audio.currentTime = saved.time;
    byId("position").textContent = "Resumed at " + clock(saved.time);
    resume.hidden = false;
  }
  ready = true;
  byId("open-marks").disabled = false;
  update(true);
}

function show(index) {
  current = index;
  page.selectedIndex = index;
  prev.disabled = !index;
  next.disabled = index === pages.length - 1;
  const nodes = document.createDocumentFragment();
  for (const [start, , speaker, text] of pages[index].lines) {
    const button = document.createElement("button");
    if (speaker) {
      const name = document.createElement("strong");
      name.textContent = speaker;
      button.append(name);
    }
    button.append(text);
    button.onclick = () => {
      audio.currentTime = start / 1000;
      audio.play().catch(() => { if (audio.error) byId("error").hidden = false; });
    };
    nodes.append(button);
  }
  if (!nodes.childNodes.length) nodes.append("Pause");
  lines.replaceChildren(nodes);
  byId("scroll").scrollTop = 0;
}

function update(force = false) {
  if (audio.error && current >= 0) return;
  if (Number.isFinite(audio.duration)) {
    const left = Math.ceil(Math.max(0, audio.duration - audio.currentTime) / audio.playbackRate);
    byId("remaining").textContent = clock(left) + " left";
  }
  const time = Math.round(audio.currentTime * 1000);
  let low = 0, high = pages.length;
  while (high - low > 1) {
    const mid = Math.floor((high + low) / 2);
    if (pages[mid].start <= time) low = mid;
    else high = mid;
  }
  if (low !== current) show(low);
  const index = pages[low].lines.findIndex(([start, end]) => time >= start && time < end);
  const target = lines.children.item(index);
  if (!force && active === target) return;
  if (active) active.removeAttribute("aria-current");
  active = target;
  if (active) {
    active.setAttribute("aria-current", "true");
    if (following) active.scrollIntoView({block:"center"});
  }
}
function jump(seconds) {
  resume.hidden = true;
  audio.currentTime = Math.max(0, Math.min(seconds, audio.duration || Infinity));
  update(true);
}
function seek(index) {
  byId("scroll").scrollTop = 0;
  if (audio.error) show(index);
  else jump(pages[index].start / 1000);
}
byId("back").onclick = () => jump(audio.currentTime - 15);
byId("ahead").onclick = () => jump(audio.currentTime + 15);
byId("restart").onclick = () => jump(0);
prev.onclick = () => seek(current - 1);
next.onclick = () => seek(current + 1);
page.onchange = () => seek(page.selectedIndex);
rate.onchange = () => { audio.playbackRate = parseFloat(rate.value); };
audio.onratechange = () => {
  const label = audio.playbackRate + "×";
  if (![...rate.options].some(option => option.value === label)) rate.add(new Option(label));
  rate.value = label;
  update();
  save();
};
follow.onclick = () => {
  following = !following;
  follow.setAttribute("aria-pressed", String(following));
  update(true);
};
audio.onplay = () => { resume.hidden = true; };
audio.ontimeupdate = () => {
  update();
  if (Math.abs(audio.currentTime - savedAt) >= 5) save();
};
audio.onseeked = () => {
  if (Math.abs(audio.currentTime - savedAt) > .1) resume.hidden = true;
  update();
  save();
};
audio.onpause = audio.onended = save;
window.addEventListener("pagehide", save);
document.addEventListener("visibilitychange", () => { if (document.hidden) save(); });
audio.onerror = () => {
  byId("error").hidden = false;
  byId("open-marks").disabled = true;
  byId("back").disabled = byId("ahead").disabled = rate.disabled = true;
};
if (audio.error) audio.onerror();
audio.onloadedmetadata = restore;
if (audio.readyState >= 1) restore();
else update();

// Keep bookmarks independent of frequent playback saves and the end-of-book reset.
const markKey = key + ".bookmarks";
const bookmarks = byId("bookmarks"), markName = byId("mark-name"), marks = byId("marks");
const undoMark = byId("undo-mark"), addMark = byId("add-mark");
let markTime, savedMarks = [], deletedMark, temporary = false;
function loadMarks() {
  if (temporary) return;
  let raw;
  try { raw = localStorage.getItem(markKey); }
  catch { temporary = true; return; }
  try {
    const stored = JSON.parse(raw);
    savedMarks = Array.isArray(stored) ? stored.filter(mark =>
      Number.isFinite(mark?.time) && mark.time >= 0 && mark.time <= audio.duration &&
      typeof mark.name === "string" && mark.name.trim() && mark.name.length <= markName.maxLength
    ) : [];
  } catch { savedMarks = []; }
}
function changeMarks(message) {
  if (!temporary) {
    try { localStorage.setItem(markKey, JSON.stringify(savedMarks)); }
    catch { temporary = true; }
  }
  renderMarks(message);
}
function renderMarks(message) {
  byId("mark-warning").hidden = !temporary;
  undoMark.hidden = !deletedMark;
  byId("mark-status").textContent = message ||
    (savedMarks.length ? "Choose a bookmark to jump there." : "No bookmarks yet.");
  marks.replaceChildren();
  savedMarks.forEach((mark, index) => {
    const row = document.createElement("li"), go = document.createElement("button");
    const time = document.createElement("strong"), remove = document.createElement("button");
    row.className = "mark-row";
    time.textContent = clock(mark.time);
    go.append(time, mark.name);
    go.onclick = () => {
      bookmarks.close();
      jump(mark.time);
      (active || page).focus();
    };
    remove.textContent = "Delete";
    remove.setAttribute("aria-label", "Delete " + mark.name + " at " + time.textContent);
    remove.onclick = () => {
      deletedMark = {index, mark};
      savedMarks.splice(index, 1);
      changeMarks("Bookmark deleted.");
      undoMark.focus();
    };
    row.append(go, remove);
    marks.append(row);
  });
}
byId("open-marks").onclick = () => {
  // Capture the requested instant even if narration continues while typing.
  markTime = audio.currentTime;
  byId("mark-time").textContent = clock(markTime);
  loadMarks();
  deletedMark = null;
  renderMarks();
  markName.value = "";
  addMark.disabled = true;
  bookmarks.showModal();
  bookmarks.scrollTop = marks.scrollTop = 0;
};
byId("close-marks").onclick = () => bookmarks.close();
markName.oninput = () => { addMark.disabled = !markName.value.trim(); };
bookmarks.querySelector("form").onsubmit = event => {
  event.preventDefault();
  const name = markName.value.trim();
  if (!name) return;
  savedMarks.unshift({time:markTime, name});
  deletedMark = null;
  changeMarks("Bookmark added at " + clock(markTime) + ".");
  markName.value = "";
  addMark.disabled = true;
  marks.scrollTop = 0;
  markName.focus();
};
undoMark.onclick = () => {
  const {index, mark} = deletedMark;
  savedMarks.splice(index, 0, mark);
  deletedMark = null;
  changeMarks("Bookmark restored.");
  marks.children[index].firstChild.focus();
};

const search = byId("search"), query = byId("query"), results = byId("results");
const batch = 20;
let hits = [], offset = 0;
function renderHits(start) {
  offset = start;
  const end = Math.min(start + batch, hits.length);
  byId("matches").textContent = hits.length ? (start + 1) + "–" + end + " of " + hits.length : "No matches";
  byId("earlier").disabled = !start;
  byId("later").disabled = end === hits.length;
  results.replaceChildren();
  for (const [section, index, match] of hits.slice(start, end)) {
    const item = pages[section], line = item.lines[index];
    const time = line ? line[0] : item.start;
    const button = document.createElement("button"), name = document.createElement("strong");
    name.textContent = clock(time / 1000) + " · " + item.title;
    button.append(name);
    if (line) {
      const from = Math.max(0, match - 40), text = line[3];
      if (line[2]) button.append(line[2] + " · ");
      button.append((from ? "…" : "") + text.slice(from, from + 150) + (text.length > from + 150 ? "…" : ""));
    }
    button.onclick = () => {
      search.close();
      if (!line) seek(section);
      else if (audio.error) show(section);
      else jump(time / 1000);
      const target = lines.children[index];
      if (target) target.focus();
      else page.focus();
    };
    results.append(button);
  }
  search.scrollTop = 0;
}
byId("find").onclick = () => { search.showModal(); query.select(); };
query.oninput = () => {
  hits = [];
  results.replaceChildren();
  byId("matches").textContent = "";
  byId("earlier").disabled = byId("later").disabled = true;
};
byId("close").onclick = () => search.close();
byId("earlier").onclick = () => renderHits(offset - batch);
byId("later").onclick = () => renderHits(offset + batch);
search.querySelector("form").onsubmit = event => {
  event.preventDefault();
  const term = query.value.trim().toLowerCase();
  hits = [];
  if (term) pages.forEach((item, section) => {
    if (item.title.toLowerCase().includes(term)) hits.push([section, -1]);
    item.lines.forEach(([, , speaker, text], index) => {
      const match = text.toLowerCase().indexOf(term);
      if (match >= 0 || String(speaker || "").toLowerCase().includes(term)) hits.push([section, index, match]);
    });
  });
  renderHits(0);
};
</script>
</body>
</html>
""")
