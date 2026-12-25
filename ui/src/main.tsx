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
  MessagesSquare,
  NotebookPen,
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
  useApp,
  Context,
  type Page,
  type Job,
  type Approval,
  type Setup,
  type Book,
  type Model,
  type PlayItem,
  type Note,
  type Request,
  media,
  engine,
  qs,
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
import { Notebook } from "./Notebook"
import { Assistant, useAccess } from "./Assistant"

const navIcons = {
  Library: LibraryBig,
  Overview: BookOpen,
  Script: ScrollText,
  "Voice cast": UsersRound,
  Pronunciations: Languages,
  Notebook: NotebookPen,
  Assistant: MessagesSquare,
  Export: PackageOpen,
  Voices: AudioLines,
  Connections: Cable,
}

const active = (j: Job | null) => j?.state === "running" || j?.state === "stopping"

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
  const [confirm, setConfirm] = useState<(Approval & { fn: (v: boolean) => void }) | null>(null)
  const bookId = useRef(""),
    opening = useRef(0),
    playback = useRef(0),
    latestJob = useRef(""),
    assistantRevision = useRef(0),
    latestRefresh = useRef(0),
    main = useRef<HTMLElement>(null)
  const [player, setPlayer] = useState<{ clips: PlayItem[]; index: number; title: string } | null>(null)
  const [audio] = useState(() => new Audio()),
    [paused, pause] = useState(false),
    [speed, setSpeed] = useState(1),
    [time, seek] = useState(0),
    [length, setLength] = useState(0)
  const clip = player?.clips[player.index],
    busy = active(job)
  const notify = (message: string, error = false) => setNote({ message, error })
  const error = (reason: unknown) => notify(reason instanceof Error ? reason.message : String(reason), true)
  const access = useAccess(revision, error)
  function beginPlayback() {
    const id = ++playback.current
    return () => playback.current === id
  }
  function play(clips: PlayItem[], title = "") {
    playback.current++
    if (!clips.length) return
    setPlayer({ clips, index: 0, title })
    pause(false)
  }
  function stopAudio() {
    audio.pause()
    setPlayer(null)
  }
  function stop() {
    playback.current++
    stopAudio()
  }
  function next(inc: number) {
    pause(false)
    setPlayer((current) => {
      if (!current || current.index + inc >= current.clips.length) return null
      return { ...current, index: Math.max(0, current.index + inc) }
    })
  }
  useEffect(() => {
    audio.defaultPlaybackRate = speed
    audio.playbackRate = speed
  }, [audio, speed, clip])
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
      const silence = clip.kind === "silence" ? clip.before || 0 : 0
      timer = window.setTimeout(() => next(1), (silence + (clip.pause || 0)) / audio.playbackRate)
    }
    audio.onended = advance
    if (clip.kind === "silence" || audio.ended) advance()
    else {
      timer = window.setTimeout(
        () =>
          audio.play().catch(() => {
            if (active) pause(true)
          }),
        audio.currentTime > 0 ? 0 : (clip.before || 0) / audio.playbackRate,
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
    opening.current++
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
    const request = ++opening.current
    const data = await api<Book>("books/" + id)
    if (request !== opening.current) return
    stop()
    bookId.current = id
    setBook(data)
    navigate("Overview")
  }
  async function refresh() {
    const id = bookId.current
    const request = ++latestRefresh.current
    const [s, b] = await Promise.all([
      api<Setup>("setup"),
      id ? api<Book>("books/" + id) : Promise.resolve(null),
    ])
    if (request !== latestRefresh.current) return
    setSetup(s)
    if (bookId.current === id) setBook(b)
    rev((r) => r + 1)
  }
  async function follow(j: Job, options?: { then?: (job: Job) => void; noPlay?: boolean }, data?: Request) {
    latestJob.current = j.id
    setJob(j)
    let retries = 0
    while (active(j)) {
      await new Promise((r) => setTimeout(r, Date.now() / 1000 - j.started > 6 ? 650 : 180))
      try {
        j = await api<Job>("status" + qs({ id: j.id }))
        if (latestJob.current !== j.id) return null
        retries = 0
        setJob(j)
      } catch (e) {
        if (latestJob.current !== j.id) return null
        if (++retries > 4) {
          latestJob.current = ""
          setJob(null)
          throw e
        }
      }
    }
    if (j.name === "Import book" && j.state === "done") await open(j.book)
    if (!["Voice preview", "Test connection"].includes(j.name)) {
      await refresh()
      assistantRevision.current = Math.max(assistantRevision.current, j.assistantRevision ?? 0)
    }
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
    else if (
      j.name === "Book access" ||
      j.name === "Review speakers" ||
      (!options?.noPlay && j.name !== "Import book")
    )
      notify(j.message)
    options?.then?.(j)
    return j
  }
  useEffect(() => {
    refresh().catch(error)
  }, [])
  useEffect(() => {
    // While a job is running, follow() polls its specific ID. Between jobs,
    // listen for chat edits and jobs that may already have finished.
    if (busy) return
    let closed = false,
      timer: number,
      first = !latestJob.current
    async function poll() {
      const previous = latestJob.current
      try {
        const status = await api<Job>("status")
        if (closed || previous !== latestJob.current) return
        const resume = first && active(status)
        first = false
        if (status.id !== previous && (status.assistant || resume)) {
          const tracking = follow(status, { noPlay: status.assistant }).catch(error)
          // Show casting edits immediately, even if the same poll discovers a long export.
          if (!active(status)) await tracking
        }
        if (!closed && status.assistantRevision && status.assistantRevision > assistantRevision.current) {
          await refresh()
          assistantRevision.current = Math.max(assistantRevision.current, status.assistantRevision)
        }
      } catch (e) {
        if (!closed) error(e)
      } finally {
        if (!closed) timer = window.setTimeout(poll, 1000)
      }
    }
    poll()
    return () => {
      closed = true
      clearTimeout(timer)
    }
  }, [busy])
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
      if (options?.noPlay && data.kind === "record") stopAudio()
      else stop()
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
    beginPlayback,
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
        {p === "Assistant" && !!access.data?.grants.length && (
          <span className="sharing-dot" title="Sharing book text" aria-label="Sharing book text" />
        )}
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
    case "Notebook":
      content = <Notebook />
      break
    case "Assistant":
      content = <Assistant access={access} />
      break
    case "Export":
      content = <Finish />
      break
    default:
      content = <Library />
  }
  const progress = book ? stats(book.chapters) : null
  const approval = job?.state === "running" ? job.approval : undefined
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
                {(["Script", "Voice cast", "Pronunciations", "Notebook", "Export"] as Page[]).map((p) =>
                  item(p),
                )}
              </div>
            </>
          ) : (
            <div className="navgroup">{item("Library")}</div>
          )}
          <div className="navgroup">
            <div className="eyebrow">Studio</div>
            {item("Voices", "Voice library")}
            {item("Connections")}
            {item("Assistant")}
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
          {job?.scene && (
            <div className="taskbar" role="region" aria-label="Scene preview">
              <Headphones />
              <div className="grow">
                <strong>Scene preview · {duration(job.scene.seconds)}</strong>
                <small>Listen to the cast together. The recorded lines are saved.</small>
              </div>
              <button
                onClick={() => {
                  if (!job.scene) return
                  if (clip?.audio === job.scene.audio) pause(!paused)
                  else play([{ audio: job.scene.audio, text: "Cast preview" }], "Scene preview")
                }}
              >
                {clip?.audio === job.scene.audio && !paused ? (
                  <>
                    <Pause />
                    Pause scene
                  </>
                ) : (
                  <>
                    <Play />
                    Play scene
                  </>
                )}
              </button>
              <button
                className="icon ghost"
                aria-label="Dismiss scene"
                onClick={() => {
                  if (clip?.audio === job.scene?.audio) stop()
                  setJob(null)
                }}
              >
                <X />
              </button>
            </div>
          )}
          {job?.clips && (
            <div className="taskbar" role="region" aria-label="Voice samples from chat">
              <Headphones />
              <div className="grow">
                <strong>Voice samples</strong>
                <small>Tell your assistant which you prefer.</small>
              </div>
              <div className="row wrap chatSamples">
                {job.clips.map(({ voice, audio }, index) => {
                  const v = setup.voices.find((v) => v.id === voice)
                  const label = "ABCD"[index] + " · " + (v?.name || voice)
                  const current = clip?.audio === audio
                  return (
                    <button
                      className={"small" + (current ? " primary" : "")}
                      key={voice}
                      title={v ? v.name + " · " + engine(v.engine) : voice}
                      onClick={() =>
                        current
                          ? pause(!paused)
                          : play([{ audio, text: v ? engine(v.engine) : voice }], label)
                      }
                    >
                      {current && !paused ? <Pause /> : <Play />}
                      <span>{label}</span>
                    </button>
                  )
                })}
              </div>
              <button
                aria-label="Dismiss voice samples"
                className="icon ghost"
                onClick={() => {
                  if (job.clips?.some((c) => c.audio === clip?.audio)) stop()
                  setJob(null)
                }}
              >
                <X />
              </button>
            </div>
          )}
          {busy && job && (
            <div className="taskbar" role="status">
              <LoaderCircle className="spin" />
              <div className="grow">
                <div className="between">
                  <strong>{job.assistant ? "Assistant · " + job.name : job.name}</strong>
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
              <button
                disabled={job.state === "stopping"}
                onClick={() => api("stop" + qs({ id: job.id }), {}).catch(error)}
              >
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
                  disabled={clip.kind === "silence" || !length}
                  aria-valuetext={duration(time) + " of " + duration(length)}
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
              <select
                aria-label="Player speed"
                title="Playback speed only"
                className="compact player-speed"
                value={speed}
                onChange={(e) => setSpeed(Number(e.target.value))}
              >
                {[0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2].map((value) => (
                  <option key={value} value={value}>
                    {value}×
                  </option>
                ))}
              </select>
              <button className="icon ghost" onClick={stop} aria-label="Close player">
                <X />
              </button>
            </div>
          )}
        </div>
      </div>
      {note && <Toast note={note} close={() => setNote(null)} />}
      {approval && job ? (
        <ApprovalDialog
          key={job.id}
          title="Allow this assistant request?"
          request={approval}
          answer={(allow) => api("approval", { id: job.id, allow })}
        />
      ) : (
        confirm && (
          <ApprovalDialog
            title="Use this connection?"
            request={confirm}
            answer={(allow) => {
              confirm.fn(allow)
              setConfirm(null)
            }}
          />
        )
      )}
    </Context.Provider>
  )
}
function ApprovalDialog({
  title,
  request,
  answer,
}: {
  title: string
  request: Approval
  answer: (allow: boolean) => void | Promise<unknown>
}) {
  const { setup, error } = useApp()
  const [pending, setPending] = useState(false)
  const providers = setup.connections.filter((p) => request.ids.includes(p.id))
  async function decide(allow: boolean) {
    if (pending) return
    setPending(true)
    try {
      await answer(allow)
    } catch (e) {
      setPending(false)
      error(e)
    }
  }
  return (
    <Modal title={title} close={() => decide(false)}>
      <p className="approval-message">{request.message}</p>
      {request.changes && (
        <ol className="speaker-changes" aria-label="Proposed speaker changes">
          {request.changes.map((change) => (
            <li key={change.line}>
              <small>
                Chapter {change.number} · Line {change.idx}
              </small>
              <strong>
                {change.before} → {change.after}
              </strong>
              <p>{change.text}</p>
            </li>
          ))}
        </ol>
      )}
      {!!request.ids.length && (
        <>
          <div className="stack">
            {providers.map((p) => (
              <div key={p.id} className="well">
                <strong>{p.name}</strong>
                <p>{p.model || "Default model"}</p>
                <SpeechRate connection={p} usage={request.byProvider?.[p.id]} />
                <small>{p.endpoint || "Signed-in command-line tool"}</small>
              </div>
            ))}
          </div>
          <p>Your provider’s plan limits or API charges may apply.</p>
        </>
      )}
      <div className="actions">
        <button disabled={pending} onClick={() => decide(false)}>
          Cancel
        </button>
        <button
          className="primary"
          disabled={pending || providers.length !== request.ids.length}
          onClick={() => decide(true)}
        >
          Continue
        </button>
      </div>
    </Modal>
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
