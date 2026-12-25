import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react"
import { createPortal } from "react-dom"
import { createRoot } from "react-dom/client"
import {
  LibraryBig,
  BookOpen,
  ScrollText,
  UsersRound,
  Languages,
  PackageOpen,
  AudioLines,
  Cable,
  ChevronLeft,
  CircleCheck,
  CircleAlert,
  X,
  Play,
  Pause,
  SkipBack,
  SkipForward,
  LoaderCircle,
  Square,
  Headphones,
} from "lucide-react"
import "@fontsource-variable/dm-sans"
import "@fontsource-variable/source-serif-4"
import "./style.css"
import {
  api,
  Context,
  type Page,
  type Job,
  type Setup,
  type Book,
  type Model,
  type PlayItem,
  type Note,
  type Request,
  media,
  duration,
  Progress,
  OpenFolder,
  Modal,
  stats,
} from "./core"
import { Library, Cover } from "./Library"
import { Script } from "./Script"
import { VoiceLibrary, Cast, Words } from "./Voices"
import { Connections } from "./Connections"
import { SpeechRate, type SpeechUsage } from "./OpenRouter"
import { Finish } from "./Finish"
import { Overview } from "./Overview"

const navIcons = {
  Library: LibraryBig,
  Overview: BookOpen,
  Script: ScrollText,
  "Voice cast": UsersRound,
  Pronunciations: Languages,
  Export: PackageOpen,
  Voices: AudioLines,
  Connections: Cable,
}

function App() {
  const [page, setPage] = useState<Page>("Library"),
    [book, setBook] = useState<Book | null>(null),
    [setup, setSetup] = useState<Setup>({
      voices: [],
      connections: [],
      folder: "",
      design: false,
      clone: false,
      audit: false,
      output: "",
      desktop: false,
    })
  const [job, setJob] = useState<Job | null>(null),
    [revision, rev] = useState(0),
    [note, setNote] = useState<Note | null>(null)
  const [confirm, setConfirm] = useState<{
    ids: string[]
    fn: (v: boolean) => void
    message: string
    byProvider?: Record<string, SpeechUsage>
  } | null>(null)
  const bookId = useRef(""),
    main = useRef<HTMLElement>(null)
  const [player, setPlayer] = useState<{ clips: PlayItem[]; index: number; title: string } | null>(null)
  const [audio] = useState(() => new Audio()),
    [paused, pause] = useState(false),
    [time, seek] = useState(0),
    [length, setLength] = useState(0)
  const clip = player?.clips[player.index],
    busy = job?.state === "running" || job?.state === "stopping"
  const notify = (message: string, error = false) => setNote({ message, error })
  const error = (reason: unknown) => notify(reason instanceof Error ? reason.message : String(reason), true)
  function play(clips: PlayItem[], title = "") {
    if (!clips.length) return
    setPlayer({ clips, index: 0, title })
    pause(false)
  }
  function stop() {
    audio.pause()
    setPlayer(null)
  }
  function next(inc: number) {
    pause(false)
    setPlayer((current) => {
      if (!current || current.index + inc >= current.clips.length) return null
      return { ...current, index: Math.max(0, current.index + inc) }
    })
  }
  useEffect(() => {
    const a = audio
    if (!clip) return
    seek(0)
    setLength(0)
    if (clip.kind !== "silence") a.src = media(clip.audio)
    a.ontimeupdate = () => seek(a.currentTime)
    a.onloadedmetadata = () => setLength(a.duration)
    a.onerror = () => {
      stop()
      notify("This take is missing or damaged. Record the line again.", true)
    }
    return () => {
      a.pause()
      a.onerror = null
      a.ontimeupdate = null
      a.onloadedmetadata = null
    }
  }, [clip, audio])
  useEffect(() => {
    if (!clip || paused) return
    let timer: number,
      active = true
    const advance = () => {
      timer = window.setTimeout(() => next(1), clip.pause || 0)
    }
    audio.onended = advance
    if (clip.kind === "silence" || audio.ended) advance()
    else {
      timer = window.setTimeout(
        () =>
          audio.play().catch(() => {
            if (active) pause(true)
          }),
        audio.currentTime > 0 ? 0 : clip.before || 0,
      )
    }
    return () => {
      active = false
      clearTimeout(timer)
      audio.pause()
      audio.onended = null
    }
  }, [clip, paused, audio])
  function navigate(p: Page) {
    setNote(null)
    setPage(p)
    if (p === "Library") {
      bookId.current = ""
      setBook(null)
      stop()
    }
  }
  useEffect(() => {
    main.current?.scrollTo(0, 0)
  }, [page, book?.id])
  async function open(id: string) {
    const data = await api<Book>("books/" + id)
    stop()
    bookId.current = id
    setBook(data)
    navigate("Overview")
  }
  async function refresh() {
    const id = bookId.current
    const [s, b] = await Promise.all([
      api<Setup>("setup"),
      id ? api<Book>("books/" + id) : Promise.resolve(null),
    ])
    setSetup(s)
    if (bookId.current === id) setBook(b)
    rev((r) => r + 1)
  }
  async function follow(j: Job, options?: { then?: (job: Job) => void; noPlay?: boolean }, data?: Request) {
    setJob(j)
    let retries = 0
    while (j.state === "running" || j.state === "stopping") {
      await new Promise((r) => setTimeout(r, Date.now() / 1000 - j.started > 6 ? 650 : 180))
      try {
        j = await api<Job>("status")
        retries = 0
        setJob(j)
      } catch (e) {
        if (++retries > 4) {
          setJob(null)
          throw e
        }
      }
    }
    if (j.name === "Import book" && j.state === "done") await open(j.book)
    if (!["Voice preview", "Test connection"].includes(j.name)) await refresh()
    if (j.state !== "done") {
      notify(j.message, j.state === "error")
      return null
    }
    if (j.review) notify(j.message, true)
    else if (j.audio && !options?.noPlay)
      play(
        [{ audio: j.audio, text: (data?.text as string) || j.message, speaker: data?.actor, id: data?.line }],
        j.name,
      )
    else if (j.export) setNote({ message: j.message, folder: j.export })
    else if (!options?.noPlay && j.name !== "Import book") notify(j.message)
    options?.then?.(j)
    return j
  }
  useEffect(() => {
    refresh().catch(error)
    api<Job>("status")
      .then((j) => {
        if (j.state === "running" || j.state === "stopping") follow(j).catch(error)
      })
      .catch(error)
  }, [])
  const run: Model["run"] = async (data, options) => {
    try {
      if (busy) return null
      let ids: string[] = []
      if (data.provider) ids = [data.provider]
      else if (
        !["design", "audit"].includes(data.kind) &&
        !(data.kind === "export" && data.formats?.every((f) => ["json", "csv"].includes(f)))
      ) {
        const voices = data.voice
          ? [data.voice]
          : book?.actors
              .filter((a) =>
                book.solo ? a.name === "Narrator" : a.n && (!data.actor || a.name === data.actor),
              )
              .map((a) => a.voice) || []
        ids = [...new Set(voices.filter((v) => v.startsWith("external:")).map((v) => v.split(":")[1]))]
      }
      let estimate = ""
      let byProvider: Record<string, SpeechUsage> | undefined
      if (data.kind === "preview" && ids.length && typeof data.text === "string") {
        byProvider = {
          [ids[0]]: {
            chars: Array.from(data.text).length,
            bytes: new TextEncoder().encode(data.text).length,
          },
        }
      }
      if (ids.length && ["record", "export", "retake", "analyze"].includes(data.kind)) {
        const plan = await api<{
          ids: string[]
          lines: number
          chars: number
          byProvider?: Record<string, SpeechUsage>
        }>("usage", data)
        ids = plan.ids
        byProvider = plan.byProvider
        if (data.kind === "analyze" && !plan.lines) {
          notify("No new lines to analyze. Edited, locked and previously analyzed lines are kept.")
          return null
        }
        estimate =
          " The selection contains " +
          plan.lines.toLocaleString() +
          (plan.lines === 1 ? " line" : " lines") +
          " and " +
          plan.chars.toLocaleString() +
          " characters."
      }
      if (ids.length) {
        const message =
          data.kind === "test"
            ? "A short test will be sent."
            : data.kind === "analyze"
              ? "Selected text, nearby lines, book title and cast names including aliases will be sent for analysis."
              : data.kind === "preview"
                ? "Your preview text will be sent."
                : "The selected voices will receive the script lines that still need audio."
        if (
          !(await new Promise<boolean>((fn) =>
            setConfirm({ ids, fn, message: message + estimate, byProvider }),
          ))
        )
          return null
      }
      stop()
      setNote(null)
      const j = await api<Job>("run", { ...data, confirmed: ids })
      return await follow(j, options, data)
    } catch (e) {
      error(e)
      return null
    }
  }
  const upload = async (body: FormData) => {
    try {
      stop()
      await follow(await api<Job>("import", body))
    } catch (e) {
      error(e)
    }
  }
  const value: Model = {
    book,
    page,
    setup,
    busy,
    job,
    revision,
    playing: paused ? undefined : clip?.id,
    following: player && player.clips.length > 1 ? clip : undefined,
    navigate,
    open,
    refresh,
    run,
    upload,
    note: notify,
    error,
    play,
    stop,
  }
  const item = (p: Page, label?: string) => {
    const Icon = navIcons[p]
    return (
      <button
        className={"nav " + (p === page ? "current" : "")}
        key={p}
        onClick={() => navigate(p)}
        aria-current={p === page ? "page" : undefined}
      >
        <Icon />
        {label || p}
      </button>
    )
  }
  let content: ReactNode
  switch (page) {
    case "Overview":
      content = <Overview />
      break
    case "Script":
      content = <Script />
      break
    case "Voice cast":
      content = <Cast />
      break
    case "Pronunciations":
      content = <Words />
      break
    case "Voices":
      content = <VoiceLibrary />
      break
    case "Connections":
      content = <Connections />
      break
    case "Export":
      content = <Finish />
      break
    default:
      content = <Library />
  }
  const progress = book ? stats(book.chapters) : null
  function decide(v: boolean) {
    confirm?.fn(v)
    setConfirm(null)
  }
  return (
    <Context.Provider value={value}>
      <div className="app">
        <aside>
          <button className="brand" onClick={() => navigate("Library")}>
            <img src="/folio.svg" alt="" />
            Folio
          </button>
          {book ? (
            <>
              <button className="back" onClick={() => navigate("Library")}>
                <ChevronLeft />
                All books
              </button>
              <button className="miniBook" onClick={() => navigate("Overview")}>
                <Cover book={book} />
                <div>
                  <strong>{book.title}</strong>
                  <small>
                    {progress ? Math.floor((progress.ready / progress.total) * 100) : 0}% recorded
                  </small>
                </div>
              </button>
              <div className="navgroup">
                {item("Overview")}
                <div className="eyebrow">Editing</div>
                {(["Script", "Voice cast", "Pronunciations", "Export"] as Page[]).map((p) => item(p))}
              </div>
            </>
          ) : (
            <div className="navgroup">{item("Library")}</div>
          )}
          <div className="navgroup">
            <div className="eyebrow">Studio</div>
            {item("Voices", "Voice library")}
            {item("Connections")}
          </div>
          <div className="grow" />
          <div className="aside-foot">
            <Headphones />
            <div>
              <strong>Audiobook studio</strong>
              <small>Saved on this PC</small>
            </div>
          </div>
        </aside>
        <div className="workspace">
          <main ref={main}>
            <div key={page + (book?.id || "")} className={"content " + page.toLowerCase().split(" ")[0]}>
              {content}
            </div>
          </main>
          {busy && job && (
            <div className="taskbar" role="status">
              <LoaderCircle className="spin" />
              <div className="grow">
                <div className="between">
                  <strong>{job.name}</strong>
                  {job.total > 0 && (
                    <span>
                      {job.done} / {job.total}
                    </span>
                  )}
                </div>
                {job.total > 0 && <Progress value={job.done / job.total} />}
                <small>
                  {job.message}
                  {job.done > 1 &&
                  job.done < job.total &&
                  job.total !== 1000 &&
                  Date.now() / 1000 - job.started > 8
                    ? " · About " +
                      duration((Date.now() / 1000 - job.started) * (job.total / job.done - 1)) +
                      " left"
                    : ""}
                </small>
              </div>
              <button disabled={job.state === "stopping"} onClick={() => api("stop", {}).catch(error)}>
                <Square />
                {job.state === "stopping" ? "Stopping…" : "Stop"}
              </button>
            </div>
          )}
          {player && clip && (
            <div className="player">
              <div className="row">
                {player.clips.length > 1 && (
                  <button
                    aria-label="Previous line"
                    className="icon ghost"
                    onClick={() => next(-1)}
                    disabled={player.index === 0}
                  >
                    <SkipBack />
                  </button>
                )}
                <button
                  aria-label={paused ? "Play" : "Pause"}
                  className="icon rounded primary big"
                  onClick={() => pause(!paused)}
                >
                  {paused ? <Play fill="currentColor" /> : <Pause fill="currentColor" />}
                </button>
                {player.clips.length > 1 && (
                  <button aria-label="Next line" className="icon ghost" onClick={() => next(1)}>
                    <SkipForward />
                  </button>
                )}
              </div>
              <div className="grow">
                <strong>
                  {clip.speaker || player.title || "Preview"} {clip.idx && <small> · Line {clip.idx}</small>}
                </strong>
                <p>{clip.text}</p>
                <input
                  aria-label="Audio position"
                  type="range"
                  value={time}
                  onChange={(e) => (audio.currentTime = Number(e.target.value))}
                  step=".01"
                  min={0}
                  max={length || 1}
                />
              </div>
              <span className="time">
                {duration(time)} / {duration(length)}
              </span>
              <button className="icon ghost" onClick={stop} aria-label="Close player">
                <X />
              </button>
            </div>
          )}
        </div>
      </div>
      {note && <Toast note={note} close={() => setNote(null)} />}
      {confirm && (
        <Modal title="Use this connection?" close={() => decide(false)}>
          <p>{confirm.message} Your provider’s plan limits or API charges may apply.</p>
          <div className="stack">
            {setup.connections
              .filter((p) => confirm.ids.includes(p.id))
              .map((p) => (
                <div key={p.id} className="well">
                  <strong>{p.name}</strong>
                  <p>{p.model || "Default model"}</p>
                  <SpeechRate connection={p} usage={confirm.byProvider?.[p.id]} />
                  <small>{p.endpoint || "Signed-in command-line tool"}</small>
                </div>
              ))}
          </div>
          <div className="actions">
            <button onClick={() => decide(false)}>Cancel</button>
            <button className="primary" onClick={() => decide(true)}>
              Continue
            </button>
          </div>
        </Modal>
      )}
    </Context.Provider>
  )
}
function Toast({ note, close }: { note: Note; close: () => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const [container, setContainer] = useState<Element>()
  useLayoutEffect(() => {
    setContainer(Array.from(document.querySelectorAll("dialog[open]")).at(-1) || document.body)
  }, [note])
  useEffect(() => {
    if (!container || !ref.current?.isConnected) return
    if (container === document.body) ref.current.showPopover?.()
    else ref.current.scrollIntoView({ block: "nearest" })
    const t = note.error ? undefined : setTimeout(close, note.folder ? 12000 : 4500)
    container.addEventListener("close", close)
    return () => {
      clearTimeout(t)
      container.removeEventListener("close", close)
    }
  }, [note, container])
  if (!container) return null
  return createPortal(
    <div
      ref={ref}
      popover={container === document.body ? "manual" : undefined}
      role="status"
      className={"toast " + (note.error ? "error" : "")}
    >
      {note.error ? <CircleAlert /> : <CircleCheck />}
      <div className="grow">{note.message}</div>
      {note.folder && <OpenFolder id={note.folder} />}
      <button aria-label="Dismiss" className="icon ghost" onClick={close}>
        <X />
      </button>
    </div>,
    container,
  )
}
createRoot(document.getElementById("root")!).render(<App />)
