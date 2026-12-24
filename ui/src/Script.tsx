import { useEffect, useRef, useState } from "react"
import {
  AudioLines,
  ArrowRight,
  Check,
  ChevronLeft,
  ChevronRight,
  Flag,
  LockKeyhole,
  LockKeyholeOpen,
  Mic,
  PenLine,
  Play,
  RotateCcw,
  Search,
  Settings2,
  SlidersHorizontal,
  Sparkles,
  Split,
  BookOpenText,
  X,
  Ellipsis,
} from "lucide-react"
import {
  useBook,
  useApp,
  useLoad,
  api,
  n,
  qs,
  stats,
  duration,
  Avatar,
  Modal,
  Field,
  Empty,
  Loading,
  type Line,
  type Lines,
  type Chapter,
} from "./core"
import { BookSettings } from "./Library"
import { WordForm } from "./Voices"
const size = 60
export function Script() {
  const book = useBook(),
    { navigate, revision, busy, playing, following, run, play, error, stop } = useApp()
  const key = "chapter." + book.id
  const [index, setIndex] = useState(() =>
      Math.min(book.chapters.length - 1, Number(sessionStorage.getItem(key) || 0)),
    ),
    [search, setSearch] = useState(""),
    [query, setQuery] = useState(""),
    [flagged, flags] = useState(() => !!sessionStorage.getItem("review." + book.id)),
    [offset, skip] = useState(0)
  const [line, edit] = useState<Line | null>(null),
    [modal, set] = useState(""),
    [actor, filter] = useState("")
  const chapter = book.chapters[index],
    close = () => set("")
  const all = stats(book.chapters),
    wide = !!(flagged || query || actor)
  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(search.trim())
      skip(0)
    }, 220)
    return () => clearTimeout(timer)
  }, [search])
  useEffect(() => {
    sessionStorage.setItem(key, String(index))
    sessionStorage.removeItem("review." + book.id)
  }, [index, book.id])
  const path =
    "books/" +
    book.id +
    "/lines" +
    qs({ chapter: wide ? "" : chapter.id, q: query, flagged, actor, offset, limit: size })
  const lines = useLoad(() => api<Lines>(path), [path, revision])
  const table = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (table.current) table.current.scrollTop = 0
  }, [path])
  useEffect(() => {
    if (lines && !lines.items.length && offset && lines.total <= offset) skip(Math.max(0, offset - size))
  }, [lines, offset])
  useEffect(() => {
    if (playing)
      table.current
        ?.querySelector("[data-playing=true]")
        ?.scrollIntoView({ block: "nearest", behavior: "smooth" })
  }, [playing, lines])
  useEffect(() => {
    if (!wide && following?.chapter === chapter.id && following.idx) {
      skip(Math.floor((following.idx - 1) / size) * size)
    }
  }, [following, chapter.id, wide])
  function reset() {
    flags(false)
    skip(0)
    setSearch("")
    setQuery("")
    filter("")
  }
  function switchChapter(i: number) {
    reset()
    setIndex(i)
    stop()
  }
  async function hear(l: Line) {
    if (l.audio) play([l])
    else await run({ book: book.id, kind: "record", line: l.id, actor: l.speaker, text: l.text })
  }
  async function record(sample = false) {
    const limit = sample ? 6 : 0
    if (chapter.ready !== chapter.total) {
      const job = await run({ kind: "record", book: book.id, chapter: chapter.id, limit }, { noPlay: true })
      if (!job) return
    }
    const clips: Line[] = []
    do {
      const page = await api<Lines>(
        "books/" +
          book.id +
          "/lines" +
          qs({ chapter: chapter.id, limit: limit || 250, offset: clips.length }),
      )
      clips.push(...page.items)
      if (limit || clips.length >= page.total || page.items.length === 0) break
    } while (true)
    play(clips, chapter.title)
  }
  return (
    <>
      <header>
        <div className="grow">
          <div className="row">
            <div className="eyebrow accent">Script</div>
            <span className="dot" />{" "}
            <small>
              {n(all.ready)} of {n(all.total)} lines recorded
            </small>
          </div>
          <div className="row">
            <h1 title={book.title}>{book.title}</h1>
            <button
              aria-label="Book details"
              title="Book details"
              className="ghost icon"
              onClick={() => set("details")}
            >
              <Settings2 />
            </button>
          </div>
        </div>
        <div className="row">
          <button onClick={() => set("analysis")} disabled={busy}>
            <Sparkles />
            Analyze
          </button>
          <button className="primary" onClick={() => navigate("Export")}>
            Make audiobook
            <ArrowRight />
          </button>
        </div>
      </header>
      {book.warnings.length > 0 && (
        <button className="banner warning" onClick={() => set("warnings")}>
          <Flag />
          {book.warnings.length} import note{book.warnings.length > 1 ? "s" : ""} · See what needs checking
          <ChevronRight />
        </button>
      )}
      <div className="chapterbar">
        <div className="row grow">
          <button
            className="icon"
            aria-label="Previous chapter"
            disabled={!index}
            onClick={() => switchChapter(index - 1)}
          >
            <ChevronLeft />
          </button>
          <select
            aria-label="Chapter"
            className="chapterPick"
            onChange={(e) => switchChapter(Number(e.target.value))}
            value={wide ? "all" : index}
          >
            {wide && (
              <option value="all" disabled>
                All chapters
              </option>
            )}
            {book.chapters.map((c, i) => (
              <option key={c.id} value={i}>
                {c.title}
                {c.ready === c.total ? " ✓" : ""}
              </option>
            ))}
          </select>
          <button
            className="icon"
            aria-label="Next chapter"
            disabled={index >= book.chapters.length - 1}
            onClick={() => switchChapter(index + 1)}
          >
            <ChevronRight />
          </button>
          <button
            className="icon ghost"
            aria-label="Chapter details"
            title="View original text or rename chapter"
            onClick={() => set("source")}
          >
            <Ellipsis />
          </button>
        </div>
        {!wide && (
          <div className="row">
            <button disabled={busy} className="ghost" onClick={() => record(true).catch(error)}>
              <Play />
              Play sample
            </button>
            <button disabled={busy} onClick={() => record().catch(error)}>
              {chapter.ready === chapter.total ? (
                <>
                  <Play />
                  Play chapter
                </>
              ) : (
                <>
                  <Mic />
                  {chapter.ready ? "Resume chapter" : "Record chapter"}
                </>
              )}
            </button>
          </div>
        )}
        {wide && (
          <button className="ghost" onClick={reset}>
            <X />
            Clear filters
          </button>
        )}
      </div>
      {wide && flagged && (
        <p className="review-intro">
          Showing flagged passages across the book. Select a line to see context, correct it or approve the
          take.
        </p>
      )}
      <div className="script-sheet panel">
        <div className="filters">
          <label className="search">
            <Search />
            <input
              placeholder="Search book"
              aria-label="Search book"
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          <select
            className="compact"
            aria-label="Filter by speaker"
            value={actor}
            onChange={(e) => {
              filter(e.target.value)
              skip(0)
            }}
          >
            <option value="">All speakers</option>
            {book.actors.map((a) => (
              <option key={a.id}>{a.name}</option>
            ))}
          </select>
          <button
            className={flagged ? "attention small" : "small ghost"}
            aria-pressed={flagged}
            onClick={() => {
              flags(!flagged)
              skip(0)
            }}
          >
            <Flag />
            Review <span className="count">{n(all.flagged)}</span>
          </button>
          <div className="grow" />
          <small>{lines ? n(lines.total) + " lines" : ""}</small>
        </div>
        <div className="table" ref={table}>
          {!lines ? (
            <Loading />
          ) : !lines.items.length ? (
            <Empty>
              {flagged ? "No flagged lines in this selection." : "No lines found."}
              <button onClick={reset}>Show chapter</button>
            </Empty>
          ) : (
            lines.items.map((l) => (
              <div
                className={"line " + (l.id === playing ? "playing " : "") + (l.audio ? "ready" : "")}
                key={l.id}
                data-playing={l.id === playing}
              >
                <span className="number">
                  {wide ? l.number + "·" : ""}
                  {l.idx}
                </span>
                <button className="line-button" title="Edit line" onClick={() => edit(l)}>
                  <span className="speaker">
                    <Avatar name={l.speaker} />
                    <strong>{l.speaker}</strong>
                  </span>
                  <span className={"text " + l.kind}>
                    {l.kind === "silence" ? "Pause · " + duration(l.pause / 1000) : l.text}
                  </span>
                  <span className="tags" title={l.issue || l.review}>
                    {l.locked ? <LockKeyhole /> : null}
                    {(l.review || l.issue) && <Flag className="flag" aria-label={l.issue || l.review} />}
                    <PenLine className="pen" />
                  </span>
                </button>
                <button
                  className={"icon rounded " + (l.audio ? "listen" : "ghost")}
                  disabled={busy || l.kind === "silence"}
                  aria-label={(l.audio ? "Play" : "Record") + " line " + l.idx}
                  title={l.audio ? "Play line" : "Record and listen"}
                  onClick={() => hear(l)}
                >
                  {l.audio ? <AudioLines /> : <Play />}
                </button>
              </div>
            ))
          )}
        </div>
        <div className="sheet-footer">
          <small>Select a line to edit its speaker, text or delivery.</small>
          {lines && lines.total > size && (
            <div className="row">
              <button
                className="icon ghost small"
                aria-label="Previous lines"
                disabled={offset === 0}
                onClick={() => skip(offset - size)}
              >
                <ChevronLeft />
              </button>
              <small>
                {n(offset + 1)}–{n(offset + lines.items.length)} of {n(lines.total)}
              </small>
              <button
                className="icon ghost small"
                aria-label="Next lines"
                disabled={offset + size >= lines.total}
                onClick={() => skip(offset + size)}
              >
                <ChevronRight />
              </button>
            </div>
          )}
        </div>
      </div>
      {line && <EditLine line={line} close={() => edit(null)} />}
      {modal === "details" && <BookSettings close={close} />}
      {modal === "analysis" && <Analysis close={close} chapter={chapter} />}
      {modal === "source" && <Source close={close} chapter={chapter} />}
      {modal === "warnings" && (
        <Modal title="Import notes" close={close}>
          {book.warnings.map((w) => (
            <p key={w}>{w}</p>
          ))}
        </Modal>
      )}
    </>
  )
}

function Source({ chapter, close }: { chapter: Chapter; close: () => void }) {
  const { busy, error, refresh } = useApp()
  const original = useLoad(() => api<{ source: string }>("chapters/" + chapter.id), [chapter.id])
  const [title, set] = useState(chapter.title)
  return (
    <Modal title="Chapter details" close={close} wide>
      <Field label="Chapter marker">
        <input value={title} onChange={(e) => set(e.target.value)} />
      </Field>
      <div className="row">
        <BookOpenText />
        Original text
      </div>
      <pre className="source">{original?.source}</pre>
      <div className="actions">
        <button onClick={close}>Close</button>
        <button
          className="primary"
          disabled={busy || !title.trim()}
          onClick={() =>
            api("chapters/" + chapter.id + qs({ title }), {}, "PUT")
              .then(refresh)
              .then(close)
              .catch(error)
          }
        >
          Save title
        </button>
      </div>
    </Modal>
  )
}
function Analysis({ close, chapter }: { close: () => void; chapter: Chapter }) {
  const { setup, run, busy, navigate } = useApp(),
    book = useBook(),
    choices = setup.connections.filter((p) => p.kind === "analysis")
  const [provider, select] = useState(choices[0]?.id || ""),
    [scope, set] = useState("chapter")
  return (
    <Modal
      title="Analyze speakers"
      subtitle="The first pass already ran locally. A language model can refine casting and delivery."
      close={close}
    >
      <Field label="Language model">
        <select value={provider} onChange={(e) => select(e.target.value)}>
          {choices.map((p) => (
            <option value={p.id} key={p.id}>
              {p.name} · {p.model || "Default model"}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Analyze">
        <select value={scope} onChange={(e) => set(e.target.value)}>
          <option value="chapter">{chapter.title}</option>
          <option value="flagged">Flagged lines across the book</option>
          <option value="all">Entire book</option>
        </select>
      </Field>
      <p className="well">
        Edited and locked lines are protected. Changed casting or delivery clears the affected recordings.
        Your original text stays intact.
      </p>
      <div className="actions">
        <button className="ghost push" onClick={() => navigate("Connections")}>
          <SlidersHorizontal />
          Connections
        </button>
        <button
          className="primary"
          disabled={busy || !provider}
          onClick={() => {
            close()
            run({
              kind: "analyze",
              provider,
              flags: scope === "flagged",
              book: book.id,
              chapter: scope === "chapter" ? chapter.id : "",
            })
          }}
        >
          <Sparkles />
          Analyze
        </button>
      </div>
    </Modal>
  )
}
function EditLine({ line: l, close }: { line: Line; close: () => void }) {
  const { busy, refresh, run, error, play } = useApp(),
    book = useBook()
  const [draft, set] = useState(l),
    [word, showWord] = useState(false),
    [newActor, add] = useState(false)
  const context = useLoad(() => api<Line[]>("lines/" + l.id + "/context"), [l.id])
  const txt = useRef<HTMLTextAreaElement>(null)
  const change = (k: string, v: string | number) => set({ ...draft, [k]: v })
  const modified = JSON.stringify(draft) !== JSON.stringify(l),
    locked = !!l.locked
  async function save(hear = false) {
    if (modified || !hear) {
      await api("lines/" + l.id, { ...draft, approve: true }, "PUT")
      await refresh()
    }
    close()
    if (hear) {
      if (locked || (!modified && l.audio)) play([l])
      else await run({ kind: "record", book: book.id, line: l.id, actor: draft.speaker, text: draft.text })
    }
  }
  async function split() {
    const pos = txt.current?.selectionStart || 0
    await api("lines/" + l.id + "/split" + qs({ position: Array.from(l.text.slice(0, pos)).length }), {})
    await refresh()
    close()
  }
  function lock() {
    api("lines/" + l.id, { locked: !locked }, "PUT")
      .then(refresh)
      .then(close)
      .catch(error)
  }
  if (word)
    return (
      <WordForm
        line={l}
        close={() => {
          showWord(false)
          close()
        }}
      />
    )
  return (
    <Modal title={"Line " + l.idx} subtitle={l.title} close={close} wide>
      {(l.issue || l.review) && (
        <div className="banner warning">
          <Flag />
          {l.issue || l.review}
        </div>
      )}
      {context && context.length > 1 && (
        <details open={!!(l.review || l.issue)}>
          <summary>Read surrounding lines</summary>
          <div className="well stack">
            {context.map((row) => (
              <p key={row.idx} className={row.idx === l.idx ? "here" : ""}>
                <strong>{row.speaker}</strong> ? {row.text}
              </p>
            ))}
          </div>
        </details>
      )}
      <fieldset disabled={busy || locked} className="stack">
        <div className="two">
          <Field label="Speaker">
            {newActor ? (
              <input
                placeholder="New character name"
                value={draft.speaker}
                onChange={(e) => change("speaker", e.target.value)}
              />
            ) : (
              <select
                value={draft.speaker}
                onChange={(e) => {
                  if (e.target.value === "__new") {
                    add(true)
                    change("speaker", "")
                  } else change("speaker", e.target.value)
                }}
              >
                {book.actors.map((a) => (
                  <option key={a.id}>{a.name}</option>
                ))}
                <option value="__new">＋ New character</option>
              </select>
            )}
          </Field>
          <Field label="Passage">
            <select value={draft.kind} onChange={(e) => change("kind", e.target.value)}>
              {[
                ...new Set([
                  "narration",
                  "dialogue",
                  "heading",
                  "thought",
                  "poetry",
                  "letter",
                  "footnote",
                  "table",
                  "silence",
                  l.kind,
                ]),
              ].map((k) => (
                <option key={k} value={k}>
                  {k === "silence" ? "Silence · skip text" : k[0].toUpperCase() + k.slice(1)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <Field label="Script text">
          <textarea
            className="serif"
            ref={txt}
            value={draft.text}
            rows={3}
            onChange={(e) => change("text", e.target.value)}
          />
        </Field>
        <div className="row">
          <button className="small ghost" onClick={() => showWord(true)} disabled={modified}>
            Pronunciation
          </button>
          <button className="small ghost" disabled={modified} onClick={() => split().catch(error)}>
            <Split />
            Split at cursor
          </button>
          {draft.text !== l.original && (
            <button className="ghost small" onClick={() => change("text", l.original)}>
              <RotateCcw />
              Original
            </button>
          )}
        </div>
        <div className="two">
          {(["emotion", "delivery"] as const).map((k) => (
            <Field key={k} label={k === "emotion" ? "Emotion" : "Delivery"}>
              <input value={draft[k]} onChange={(e) => change(k, e.target.value)} />
            </Field>
          ))}
        </div>
        <div className="three">
          <Field label={"Speed · " + draft.speed.toFixed(2) + "×"}>
            <input
              type="range"
              min=".7"
              max="1.4"
              step=".05"
              value={draft.speed}
              onChange={(e) => change("speed", +e.target.value)}
            />
          </Field>
          {(["before", "pause"] as const).map((k) => (
            <Field key={k} label={(k === "before" ? "Before" : "After") + " (ms)"}>
              <input
                type="number"
                min="0"
                max="10000"
                value={draft[k]}
                onChange={(e) => change(k, +e.target.value)}
              />
            </Field>
          ))}
        </div>
      </fieldset>
      <small>
        {locked
          ? "This performance is protected from voice and script changes."
          : "Emotion and delivery depend on your voice engine. Saving marks this line reviewed."}
      </small>
      <div className="actions wrap">
        {l.audio && (
          <>
            <button className="ghost push" disabled={busy || modified} onClick={lock}>
              {locked ? (
                <>
                  <LockKeyholeOpen />
                  Unlock
                </>
              ) : (
                <>
                  <LockKeyhole />
                  Lock
                </>
              )}
            </button>
            {!locked && !modified && (
              <button
                disabled={busy}
                onClick={() => {
                  close()
                  run({ kind: "retake", book: book.id, line: l.id, actor: l.speaker, text: l.text })
                }}
              >
                <RotateCcw />
                Retake
              </button>
            )}
          </>
        )}
        <button
          disabled={busy || !draft.speaker.trim() || draft.kind === "silence"}
          onClick={() => save(true).catch(error)}
        >
          <Play />
          {modified ? "Save & play" : "Listen"}
        </button>
        <button
          className="primary"
          disabled={busy || !draft.speaker.trim()}
          onClick={() => save().catch(error)}
        >
          <Check />
          {modified ? "Save changes" : l.review || l.issue ? "Approve" : "Done"}
        </button>
      </div>
    </Modal>
  )
}
