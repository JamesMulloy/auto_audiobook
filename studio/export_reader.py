"""An offline reader that only puts a small section of the book into the DOM."""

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
    path.write_text(
        _PAGE.substitute(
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
.inner, main { width:min(100%,49rem); margin:auto; padding:1rem 1.3rem }
h1 { font:600 clamp(1rem,4vw,1.65rem) Georgia,serif; margin:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
p { margin:.25rem 0 0; color:var(--muted); font-size:.87rem }
audio { width:100%; height:44px; margin:.9rem 0 .6rem }
nav { display:flex; gap:.45rem; flex-wrap:wrap; align-items:center }
button,select { color:inherit; background:transparent; font:inherit; cursor:pointer; padding:.46rem .6rem; border:1px solid var(--rule); border-radius:.6rem }
nav button,select { font-size:.89rem; min-height:40px }
button:disabled { opacity:.35; cursor:default }
button:enabled:hover,button[aria-pressed="true"] { background:var(--glow); color:var(--accent) }
:focus-visible { outline:2px solid var(--accent); outline-offset:2px }
#page { flex:1; min-width:6rem; width:100% }
#scroll { flex:1; overflow:auto }
main { display:grid; gap:.35rem; padding-block:1.5rem 35vh }
main button { text-align:start; border-color:transparent; font:1.22rem/1.58 Georgia,serif; white-space:pre-wrap; overflow-wrap:anywhere; padding:.7rem 1rem }
main button[aria-current] { border-color:var(--accent); background:var(--glow) }
strong { display:block; font:600 .8rem system-ui,sans-serif; color:var(--accent); margin-bottom:.25rem }
footer { border:0; border-top:1px solid var(--rule) }
footer .inner { display:flex; align-items:center; justify-content:space-between; gap:.8rem; color:var(--muted); font-size:.82rem; padding-block:.55rem }
#error { color:var(--ink); font-weight:600 }
@media(max-width:34rem) {
  .inner,main { padding-inline:.8rem }
  main button { font-size:1.12rem; padding:.6rem .7rem }
  nav { gap:.3rem }
  nav button,select { padding:.38rem .45rem }
}
</style>
</head>
<body>
<header>
  <div class="inner">
    <h1>$title</h1>
    <p>$author</p>
    <audio id="audio" controls preload="metadata" src="$audio"></audio>
    <p id="error" hidden>Keep this page with the Audiobook folder and its MP3 to play the recording.</p>
    <nav aria-label="Playback">
      <button id="prev" aria-label="Previous section" title="Previous section">←</button>
      <select id="page" aria-label="Chapter and section"></select>
      <button id="next" aria-label="Next section" title="Next section">→</button>
      <select id="rate" aria-label="Playback speed">
        <option>0.75×</option><option selected>1×</option><option>1.25×</option>
        <option>1.5×</option><option>1.75×</option><option>2×</option>
      </select>
    </nav>
  </div>
</header>
<div id="scroll"><main id="lines" aria-label="Transcript"></main></div>
<footer>
  <div class="inner"><span>Choose a line to play from there.</span>
  <button id="follow" aria-pressed="true">Follow audio</button></div>
</footer>
<script id="book" type="application/json">$data</script>
<script>
"use strict";
const byId = id => document.getElementById(id);
const pages = JSON.parse(byId("book").textContent);
const audio = byId("audio"), page = byId("page"), lines = byId("lines");
const prev = byId("prev"), next = byId("next"), follow = byId("follow");
let current = -1, active = null, following = true;
pages.forEach((item, i) => page.add(new Option(item.title, i)));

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
function seek(index) {
  show(index);
  audio.currentTime = pages[index].start / 1000;
  if (!audio.error) update(true);
}
prev.onclick = () => seek(current - 1);
next.onclick = () => seek(current + 1);
page.onchange = () => seek(page.selectedIndex);
byId("rate").onchange = event => { audio.playbackRate = parseFloat(event.target.value); };
follow.onclick = () => {
  following = !following;
  follow.setAttribute("aria-pressed", String(following));
  update(true);
};
audio.ontimeupdate = audio.onseeked = () => update();
audio.onerror = () => { byId("error").hidden = false; };
if (audio.error) audio.onerror();
update();
</script>
</body>
</html>
""")
