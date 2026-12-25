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
  useChapterPlayer,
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
import "./script-tools.css"
const size = 60
const pageStart = (position: number) => Math.floor(position / size) * size
type Jump = { index: number; offset: number; id?: string }
const staleLine = "This line is no longer available. Search the script to find the passage."

export function Script() {
  const book = useBook()
  const { error } = useApp()
  const key = "jump." + book.id
  const [id] = useState(() => sessionStorage.getItem(key))
  const [jump, setJump] = useState<Jump | null>()
  useEffect(() => {
    if (!id) return
    sessionStorage.removeItem(key)
    sessionStorage.removeItem("review." + book.id)
    let cancelled = false
    api<{ chapter: string; offset: number }>("books/" + book.id + "/locate/" + encodeURIComponent(id))
      .then(({ chapter, offset }) => {
        if (cancelled) return
        const index = book.chapters.findIndex((item) => item.id === chapter)
        if (index < 0 || !Number.isSafeInteger(offset) || offset < 0) throw new Error(staleLine)
        setJump({ index, offset, id })
      })
      .catch((reason) => {
        if (cancelled) return
        error(reason)
        setJump(null)
      })
    return () => {
      cancelled = true
    }
  }, [id, key])
  if (id && jump === undefined) return <Loading />
  return <ScriptSheet jump={jump} />
}

function ScriptSheet({ jump }: { jump?: Jump | null }) {
  const book = useBook(),
    { navigate, revision, busy, playing, following, run, play, error, stop } = useApp()
  const key = "chapter." + book.id
  const [index, setIndex] = useState(
      () => jump?.index ?? Math.min(book.chapters.length - 1, Number(sessionStorage.getItem(key) || 0)),
    ),
    [search, setSearch] = useState(""),
    [query, setQuery] = useState(""),
    [flagged, flags] = useState(() => !!sessionStorage.getItem("review." + book.id)),
    [offset, skip] = useState(pageStart(jump?.offset ?? 0)),
    [target, setTarget] = useState(jump)
  const [editor, edit] = useState<{ line: Line; path: string; row: number } | null>(null),
    [modal, set] = useState(""),
    [actor, filter] = useState("")
  const line = editor?.line
  const chapter = book.chapters[index],
    close = () => set("")
  const all = stats(book.chapters),
    wide = !!(flagged || query || actor)
  useEffect(() => {
    if (search.trim() === query) return
    const timer = setTimeout(() => {
      setQuery(search.trim())
      skip(0)
    }, 220)
    return () => clearTimeout(timer)
  }, [search, query])
  useEffect(() => {
    sessionStorage.setItem(key, String(index))
    sessionStorage.removeItem("review." + book.id)
  }, [index, book.id])
  const linesPath = (offset: number, limit = size) =>
    "books/" +
    book.id +
    "/lines" +
    qs({ chapter: wide ? "" : chapter.id, q: query, flagged, actor, offset, limit })
  const path = linesPath(offset)
  const page = useLoad(async () => ({ path, revision, lines: await api<Lines>(path) }), [path, revision])
  const lines =
    page?.path === path && page.revision === revision && search.trim() === query ? page.lines : undefined
  const table = useRef<HTMLDivElement>(null),
    searchBox = useRef<HTMLInputElement>(null),
    pendingFocus = useRef<{ path: string; row: number; id?: string } | null>(null)
  const row = lines?.items.findIndex((item) => item.id === line?.id) ?? -1
  const position = offset + row
  useEffect(() => {
    if (!target) return
    if (wide || search.trim() || index !== target.index || offset !== pageStart(target.offset)) {
      setTarget(null)
      return
    }
    if (!lines) return
    setTarget(null)
    const row = target.offset - offset
    const item = lines.items[row]
    if (!item || (target.id && item.id !== target.id)) {
      error(staleLine)
      return
    }
    focusRow(row)
    edit({ line: item, path, row })
  }, [target, lines, wide, search, index, offset, path])
  useEffect(() => {
    if (table.current) table.current.scrollTop = 0
    if (pendingFocus.current?.path !== path) pendingFocus.current = null
  }, [path])
  useEffect(() => {
    // A refresh removes the focused button. Only a new focus event should cancel restoration.
    function clearFocus() {
      pendingFocus.current = null
    }
    // Capture runs before the line button's onFocus records its new target.
    document.addEventListener("focusin", clearFocus, true)
    return () => document.removeEventListener("focusin", clearFocus, true)
  }, [])
  useEffect(() => {
    if (!lines || line) return
    if (offset && offset >= lines.total) {
      const last = pageStart(Math.max(0, lines.total - 1))
      if (pendingFocus.current?.path === path) pendingFocus.current = { path: linesPath(last), row: size - 1 }
      skip(last)
      return
    }
    const target = pendingFocus.current
    if (target?.path !== path) return
    if (
      !lines.items.length ||
      (document.activeElement !== document.body && !table.current?.contains(document.activeElement))
    ) {
      pendingFocus.current = null
      return
    }
    const match = lines.items.findIndex((item) => item.id === target.id)
    focusRow(match >= 0 ? match : Math.min(target.row, lines.items.length - 1))
  }, [lines, line, offset, path])
  useEffect(() => {
    if (playing)
      table.current
        ?.querySelector("[data-playing=true]")
        ?.scrollIntoView({ block: "nearest", behavior: "smooth" })
  }, [playing, lines])
  useEffect(() => {
    if (!wide && !line && !target && following?.chapter === chapter.id && following.idx) {
      skip(pageStart(following.idx - 1))
    }
  }, [following, chapter.id, wide])
  function focusRow(index: number) {
    const button = table.current?.querySelectorAll<HTMLButtonElement>(".line-button")[index]
    button?.focus({ preventScroll: true })
    button?.scrollIntoView({ block: "nearest" })
  }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        e.defaultPrevented ||
        e.isComposing ||
        e.altKey ||
        e.ctrlKey ||
        e.metaKey ||
        e.shiftKey ||
        line ||
        modal ||
        document.querySelector("dialog[open], [role=dialog], [role=menu], [role=listbox]") ||
        !(e.target instanceof HTMLElement) ||
        e.target.isContentEditable ||
        e.target.closest("input, textarea, select, [role=textbox], [role=combobox], [aria-expanded=true]")
      )
        return
      if (e.key === "/") {
        e.preventDefault()
        searchBox.current?.select()
        return
      }
      if (!lines?.items.length) return
      const current = Number(e.target.closest<HTMLElement>("[data-script-row]")?.dataset.scriptRow ?? -1)
      const selected = lines.items[current]
      if (e.key === "p" && selected?.audio && selected.kind !== "silence" && !busy && !e.repeat) {
        e.preventDefault()
        play([selected])
        return
      }
      const forward = e.key === "j" || (selected && e.key === "ArrowDown")
      const backward = e.key === "k" || (selected && e.key === "ArrowUp")
      if (!forward && !backward) return
      e.preventDefault()
      const next = current < 0 ? (forward ? 0 : lines.items.length - 1) : current + (forward ? 1 : -1)
      if (next >= 0 && next < lines.items.length) focusRow(next)
      else if (offset + next >= 0 && offset + next < lines.total) {
        const start = pageStart(offset + next)
        pendingFocus.current = { path: linesPath(start), row: offset + next - start }
        skip(start)
      }
    }
    document.addEventListener("keydown", shortcut)
    return () => document.removeEventListener("keydown", shortcut)
  })
  function closeLine() {
    if (editor)
      pendingFocus.current = { path: editor.path, id: editor.line.id, row: row >= 0 ? row : editor.row }
    edit(null)
  }
  async function move(direction: -1 | 1 | "saved") {
    const saved = direction === "saved"
    let target = saved ? position : position + direction
    let next = lines?.items[target - offset]
    if (saved || !next) {
      // Approval, recasting or editing a search match can remove it from the results.
      const { items } = await api<Lines>(linesPath(target, saved ? 2 : 1))
      const index = saved && items[0]?.id === line?.id ? 1 : 0
      target += index
      next = items[index]
    }
    if (!next) return closeLine()
    const start = pageStart(target)
    skip(start)
    edit({ line: next, path: linesPath(start), row: target - start })
  }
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
  const record = useChapterPlayer()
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
            <button disabled={busy} className="ghost" onClick={() => record(chapter, 6).catch(error)}>
              <Play />
              Play sample
            </button>
            <button disabled={busy} onClick={() => record(chapter).catch(error)}>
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
              ref={searchBox}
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
            lines.items.map((l, i) => (
              <div
                className={"line " + (l.id === playing ? "playing " : "") + (l.audio ? "ready" : "")}
                key={l.id}
                data-script-row={i}
                data-playing={l.id === playing}
              >
                <span className="number">
                  {wide ? l.number + "·" : ""}
                  {l.idx}
                </span>
                <button
                  className="line-button"
                  title="Edit line"
                  onFocus={() => {
                    pendingFocus.current = { path, id: l.id, row: i }
                  }}
                  onClick={() => edit({ line: l, path, row: i })}
                >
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
          <small className="script-keys">
            <span>
              <kbd>J</kbd> <kbd>K</kbd> Next / previous
            </span>
            <span>
              <kbd>Enter</kbd> Edit
            </span>
            <span>
              <kbd>P</kbd> Play take
            </span>
            <span>
              <kbd>/</kbd> Search
            </span>
          </small>
          {!wide && !search.trim() && chapter.total > 0 && (
            <form
              className="script-jump row"
              key={chapter.id}
              onSubmit={(event) => {
                event.preventDefault()
                const offset = Number(new FormData(event.currentTarget).get("line")) - 1
                setTarget({ index, offset })
                skip(pageStart(offset))
                event.currentTarget.reset()
              }}
            >
              <input
                type="number"
                name="line"
                min={1}
                max={chapter.total}
                required
                aria-label="Line number in current chapter"
                placeholder="Line #"
              />
              <button className="small" aria-label="Go to line" title="Go to line">
                Go
              </button>
            </form>
          )}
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
      {line && (
        <EditLine
          key={line.id}
          line={line}
          close={closeLine}
          move={move}
          position={position}
          total={row < 0 || !lines ? 0 : lines.total}
          flagged={flagged}
        />
      )}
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
function EditLine({
  line: l,
  close,
  position,
  total,
  move,
  flagged,
}: {
  line: Line
  close: () => void
  position: number
  total: number
  move: (direction: -1 | 1 | "saved") => Promise<void>
  flagged: boolean
}) {
  const { busy: running, refresh, run, error, play } = useApp(),
    book = useBook()
  const [draft, set] = useState(l),
    [word, showWord] = useState(false),
    [discard, confirmDiscard] = useState(false),
    [pending, wait] = useState(false),
    [newActor, add] = useState(false)
  const context = useLoad(
    () => api<Pick<Line, "idx" | "speaker" | "text">[]>("lines/" + l.id + "/context"),
    [l.id],
  )
  const nearby = [
    ...new Set(
      context?.filter((row) => row.idx !== l.idx && row.speaker !== draft.speaker).map((row) => row.speaker),
    ),
  ]
  const txt = useRef<HTMLTextAreaElement>(null)
  const change = (k: string, v: string | number) => set({ ...draft, [k]: v })
  const changes = Object.fromEntries(
    Object.entries(draft).filter(([key, value]) => value !== l[key as keyof Line]),
  )
  const modified = Object.keys(changes).length > 0,
    locked = !!l.locked,
    busy = running || pending,
    invalid =
      !draft.speaker.trim() || (!draft.text.trim() && (draft.kind !== "silence" || draft.text !== l.text)),
    clearsTake =
      l.audio && ["speaker", "text", "kind", "emotion", "delivery", "speed"].some((key) => key in changes),
    last = position + 1 >= total
  async function perform(action: () => Promise<void>) {
    wait(true)
    try {
      await action()
    } catch (e) {
      error(e)
    } finally {
      wait(false)
    }
  }
  function requestClose() {
    if (pending) return
    if (modified) confirmDiscard(true)
    else close()
  }
  async function save(mode: "close" | "hear" | "next") {
    const hear = mode === "hear"
    if (modified || !hear) {
      await api("lines/" + l.id, { ...changes, approve: true }, "PUT")
      await refresh()
    }
    if (mode === "next") return move("saved")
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
  async function lock() {
    await api("lines/" + l.id, { locked: !locked }, "PUT")
    await refresh()
    close()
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
  const editor = (
    <Modal title={"Line " + l.idx} subtitle={l.title} close={requestClose} wide>
      {total > 1 && (
        <div className="script-nav row wrap">
          <button
            className="small"
            aria-label="Previous passage"
            disabled={busy || modified || !position}
            onClick={() => perform(() => move(-1))}
          >
            <ChevronLeft /> Previous
          </button>
          <small>
            {n(position + 1)} of {n(total)}
            {flagged ? " flagged" : ""}
          </small>
          <button
            className="small"
            aria-label="Next passage"
            disabled={busy || modified || last}
            onClick={() => perform(() => move(1))}
          >
            Next <ChevronRight />
          </button>
          {!last && (
            <button
              className="small script-advance"
              disabled={busy || invalid}
              onClick={() => perform(() => save("next"))}
            >
              <Check />
              {!modified && (l.issue || l.review) ? "Approve & next" : "Save & next"}
            </button>
          )}
        </div>
      )}
      {(l.issue || l.review) && (
        <div className="banner warning">
          <Flag />
          {[...new Set([l.issue, l.review].filter(Boolean))].join(" · ")}
        </div>
      )}
      {context && context.length > 1 && (
        <details open={!!(l.review || l.issue)}>
          <summary>Read surrounding lines</summary>
          <div className="well stack">
            {context.map((row) => (
              <p key={row.idx} className={row.idx === l.idx ? "here" : ""}>
                <strong>{row.idx === l.idx ? draft.speaker : row.speaker}</strong> ·{" "}
                {row.idx === l.idx ? draft.text : row.text}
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
        {!locked && !!nearby.length && (
          <div className="script-nearby row wrap">
            <small>Nearby speakers</small>
            {nearby.map((name) => (
              <button
                key={name}
                className="small"
                aria-label={"Assign to " + name}
                title={"Assign to " + name}
                onClick={() => {
                  add(false)
                  change("speaker", name)
                }}
              >
                <span>{name}</span>
              </button>
            ))}
          </div>
        )}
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
          <button
            className="small ghost"
            disabled={modified || draft.kind === "silence"}
            onClick={() => perform(split)}
          >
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
          : invalid
            ? "Enter a speaker and script text. Choose Silence to skip a passage."
            : clearsTake
              ? "Saving marks this line reviewed and clears its current recording."
              : modified
                ? "Save this draft before moving to another passage. Saving marks it reviewed."
                : "Emotion and delivery depend on your voice engine. Saving marks this line reviewed."}
      </small>
      <div className="actions wrap">
        {l.audio && (
          <>
            <button className="ghost push" disabled={busy || modified} onClick={() => perform(lock)}>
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
          disabled={busy || invalid || draft.kind === "silence"}
          onClick={() => perform(() => save("hear"))}
        >
          <Play />
          {modified ? "Save & play" : "Listen"}
        </button>
        <button className="primary" disabled={busy || invalid} onClick={() => perform(() => save("close"))}>
          <Check />
          {modified ? "Save changes" : l.review || l.issue ? "Approve" : "Done"}
        </button>
      </div>
    </Modal>
  )
  return (
    <>
      {editor}
      {discard && (
        <Modal title="Discard changes?" close={() => confirmDiscard(false)}>
          <p>Your edits to line {l.idx} haven’t been saved.</p>
          <div className="actions">
            <button onClick={close}>Discard changes</button>
            <button className="primary" onClick={() => confirmDiscard(false)}>
              Keep editing
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}
