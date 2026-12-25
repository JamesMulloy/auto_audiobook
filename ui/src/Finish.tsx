import { useEffect, useState } from "react"
import {
  FileAudio,
  Flag,
  FolderOpen,
  Settings2,
  ArrowRight,
  CheckCircle2,
  Clock3,
  ScanLine,
} from "lucide-react"
import {
  api,
  useBook,
  useApp,
  stats,
  n,
  duration,
  estimatedDuration,
  Progress,
  Modal,
  OpenFolder,
  suggestSpeechCheck,
  qs,
  type Lines,
} from "./core"
import { BookSettings, Cover } from "./Library"
import { SpeechRate, type SpeechUsage } from "./OpenRouter"
import "./finish-tools.css"
const formats = [
  ["m4b", "M4B", "Audiobook with chapters & cover"],
  ["chapters", "Chapter MP3s", "One file per chapter"],
  ["mp3", "MP3", "Single audio file"],
  ["flac", "FLAC", "Lossless, compressed"],
  ["wav", "WAV", "Uncompressed audio"],
  ["html", "Read-along", "Highlighted text with MP3"],
  ["srt", "SRT", "Timed subtitles"],
  ["vtt", "VTT", "Web captions"],
  ["json", "JSON", "Script, cast & pronunciations"],
  ["csv", "CSV", "Script spreadsheet"],
]
type Usage = { ids: string[]; lines: number; chars: number; byProvider: Record<string, SpeechUsage> }

type Checkup = {
  total: number
  ready: number
  unrecorded: number
  damaged: number
  locked_damaged: number
  unavailable: number
  unknown: number
  review: number
  blocked: boolean
  issues: {
    line: string
    chapter: string
    number: number
    idx: number
    speaker: string
    reason: string
    blocking: boolean
  }[]
}

function RecordingCheckup({ chapter }: { chapter: string }) {
  const book = useBook()
  const { navigate } = useApp()
  const [open, show] = useState(false)
  const [result, setResult] = useState<Checkup | string>()
  const [pending, setPending] = useState(false)
  const close = () => show(false)
  async function check() {
    show(true)
    if (pending) return
    setPending(true)
    setResult(undefined)
    try {
      setResult(await api<Checkup>("books/" + book.id + "/checkup" + qs({ chapter })))
    } catch (err) {
      setResult(err instanceof Error ? err.message : String(err))
    } finally {
      setPending(false)
    }
  }
  const report = typeof result === "object" ? result : undefined
  const summary =
    report &&
    (report.blocked
      ? "Fix these issues before exporting"
      : report.issues.length
        ? "Review these lines before exporting"
        : report.unrecorded
          ? "Recording needed"
          : report.total
            ? "All recordings ready"
            : "No lines to check")
  return (
    <>
      <div className="between wrap checkup-trigger">
        <button className="link" onClick={check} aria-haspopup="dialog">
          <ScanLine /> Check recordings
        </button>
        {report && (
          <button className="link" onClick={() => show(true)}>
            {report.blocked ? "View blockers" : "View results"} <ArrowRight />
          </button>
        )}
        {pending && !open && <small role="status">Checking recordings…</small>}
      </div>
      {open && (
        <Modal
          title="Check recordings"
          subtitle={book.chapters.find((c) => c.id === chapter)?.title || "Entire book"}
          close={close}
          wide
        >
          {pending && <p role="status">Checking recordings and voices. No audio will be generated.</p>}
          {typeof result === "string" && <p role="alert">Couldn’t check recordings. {result}</p>}
          {report && (
            <>
              <div className={"checkup-summary" + (report.blocked ? " warning" : "")} role="status">
                <strong>{summary}</strong>
                <div>
                  {n(report.ready)} of {n(report.total)} ready · {n(report.unrecorded)} unrecorded
                </div>
                {report.unrecorded > 0 && !report.blocked && (
                  <div>Record &amp; export creates missing takes.</div>
                )}
                {report.damaged > 0 && (
                  <div>{n(report.damaged)} missing or damaged · Record these lines again.</div>
                )}
                {report.locked_damaged > 0 && (
                  <div>{n(report.locked_damaged)} locked without usable audio · Unlock in Script first.</div>
                )}
                {report.unavailable > 0 && (
                  <div>
                    {n(report.unavailable)} with unavailable voices · Choose another voice in Voice cast.
                  </div>
                )}
                {report.unknown > 0 && (
                  <div>{n(report.unknown)} with unknown speakers · Assign a speaker in Script.</div>
                )}
                {report.review > 0 && (
                  <div>{n(report.review)} flagged for review · Check the text and audio in Script.</div>
                )}
              </div>
              {report.issues.length > 0 && (
                <section>
                  <strong>{report.issues.length === 50 ? "First 50 issues" : "Lines to check"}</strong>
                  <ul className="checkup-issues">
                    {report.issues.map((issue) => (
                      <li key={issue.line} className="between">
                        <div className="grow">
                          <small>
                            Chapter {issue.number} · Line {issue.idx} · {issue.speaker || "Unknown speaker"}
                          </small>
                          <div>
                            {issue.blocking && <strong className="accent">Blocking · </strong>}
                            {issue.reason}
                          </div>
                        </div>
                        <button
                          className="link"
                          onClick={() => {
                            sessionStorage.setItem("jump." + book.id, issue.line)
                            navigate("Script")
                          }}
                        >
                          Open line <ArrowRight />
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </>
          )}
          <div className="actions wrap">
            {!!report?.unavailable && (
              <button className="link push" onClick={() => navigate("Voice cast")}>
                Voice cast <ArrowRight />
              </button>
            )}
            {!pending && <button onClick={check}>{report ? "Check again" : "Try again"}</button>}
            <button className="primary" onClick={close}>
              Close
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}

function RecordingChecks({
  chapter,
  formats,
  missing,
}: {
  chapter: string
  formats: string[]
  missing: number
}) {
  const book = useBook()
  const { setup, navigate } = useApp()
  const cast = book.actors.filter((a) => (book.solo ? a.name === "Narrator" : a.n > 0))
  const connected = cast.some((a) => a.voice.startsWith("external:"))
  const [usage, estimate] = useState<Usage | null>()
  const [unavailable, warn] = useState<string | null>()

  useEffect(() => {
    let active = true
    const available = new Set(setup.voices.filter((v) => v.available).map((v) => v.id))
    const absent = new Set(cast.filter((a) => !available.has(a.voice)).map((a) => a.name))
    // Cast counts cover the whole book. Only warn about a voice needed for a new take.
    async function checkVoices() {
      if (!missing || !absent.size) return
      if (book.solo) return warn("Narrator")
      const actor = absent.size === 1 ? [...absent][0] : ""
      let offset = 0
      while (active) {
        const page = await api<Lines>(
          "books/" + book.id + "/lines" + qs({ chapter, actor, offset, limit: 250 }),
        )
        if (!active) return
        const line = page.items.find((l) => !l.audio && l.kind !== "silence" && absent.has(l.speaker))
        if (line) return warn(line.speaker)
        offset += page.items.length
        if (!page.items.length || offset >= page.total) return
      }
    }
    const timer = window.setTimeout(() => {
      checkVoices().catch(() => active && warn(null))
      if (connected)
        api<Usage>("usage", { kind: "export", book: book.id, chapter, formats })
          .then((result) => active && estimate(result))
          .catch(() => active && estimate(null))
    }, 150)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [book, setup, chapter, formats, missing, connected])

  return (
    <>
      <RecordingCheckup chapter={chapter} />
      {unavailable === null && <small>Couldn’t check voice availability.</small>}
      {unavailable && (
        <button className="warning banner" onClick={() => navigate("Voice cast")}>
          Voice unavailable for {unavailable} · Check cast <ArrowRight />
        </button>
      )}
      {connected && (
        <div className="export-usage" aria-live="polite">
          {usage === undefined ? (
            <small>Checking connected speech…</small>
          ) : usage === null ? (
            <small>Couldn’t estimate connected speech. Charges may apply.</small>
          ) : !usage.lines ? (
            <small>No connected speech needed.</small>
          ) : (
            <>
              <strong>
                Connected speech · {n(usage.lines)} {usage.lines === 1 ? "line" : "lines"} · {n(usage.chars)}{" "}
                characters
              </strong>
              {usage.ids.map((id) => {
                const connection = setup.connections.find((p) => p.id === id)
                return (
                  <div key={id}>
                    {connection?.name || id}
                    {connection?.adapter === "openrouter" ? (
                      <SpeechRate connection={connection} usage={usage.byProvider?.[id]} />
                    ) : (
                      <small> · Provider charges may apply</small>
                    )}
                  </div>
                )
              })}
            </>
          )}
        </div>
      )}
    </>
  )
}

export function Finish() {
  const book = useBook(),
    { navigate, busy, run, setup, refresh, error, revision } = useApp()
  const storageKey = "export." + book.id
  const saved = JSON.parse(sessionStorage.getItem(storageKey) || "{}")
  const [selection, set] = useState<string>(saved.scope || ""),
    [chosen, choose] = useState<string[]>(saved.formats || ["m4b"]),
    [starting, start] = useState(false),
    [details, show] = useState(false)
  const scope = book.chapters.some((c) => c.id === selection) ? selection : ""
  const locked = busy || starting
  const audit = setup.audit && book.language.toLowerCase() === "english"
  const [checking, check] = useState<boolean>(saved.check_speech ?? suggestSpeechCheck(book))
  function review() {
    sessionStorage.setItem("review." + book.id, "1")
    navigate("Script")
  }
  async function make() {
    if (locked || !chosen.length) return
    const params = { check_speech: audit && needsAudio && checking, formats: chosen, scope }
    sessionStorage.setItem(storageKey, JSON.stringify({ ...params, check_speech: checking }))
    start(true)
    try {
      await run({ kind: "export", book: book.id, chapter: scope, ...params })
    } finally {
      start(false)
    }
  }
  const list = book.chapters.filter((c) => !scope || c.id === scope),
    t = stats(list),
    needsAudio = chosen.some((f) => !["csv", "json"].includes(f)),
    missing = t.total - t.ready,
    runtime = estimatedDuration(t)
  const toggle = (id: string) =>
    choose(chosen.includes(id) ? chosen.filter((k) => k !== id) : [...chosen, id])
  return (
    <>
      <header>
        <div>
          <h1>Make audiobook</h1>
          <p>
            {!chosen.length
              ? "Choose at least one file format."
              : needsAudio
                ? "Folio records missing lines, balances the volume and saves a new folder."
                : "Save the script in a new folder without recording audio."}
          </p>
        </div>
      </header>
      <div className="export-grid">
        <div className="stack">
          <div className="panel padded">
            <div className="row book-summary">
              <Cover book={book} />
              <div className="grow">
                <h3>{book.title}</h3>
                <p>{book.author}</p>
                {book.solo && <small>One voice · Narrator reads every part</small>}
              </div>
              <button
                className="icon ghost"
                disabled={locked}
                aria-label="Book details"
                onClick={() => show(true)}
              >
                <Settings2 />
              </button>
            </div>
            <select
              aria-label="Export selection"
              disabled={locked}
              value={scope}
              onChange={(e) => set(e.target.value)}
            >
              <option value="">Entire book · {book.chapters.length} chapters</option>
              {book.chapters.map((c) => (
                <option value={c.id} key={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
            <div className="export-summary" role="group" aria-label="Export preflight">
              <div className="between wrap">
                <strong>
                  {n(t.total)} {t.total === 1 ? "line" : "lines"} · {chosen.length}{" "}
                  {chosen.length === 1 ? "format" : "formats"}
                </strong>
                {needsAudio && (
                  <small className="row">
                    <Clock3 /> Runtime {missing ? "~" : ""}
                    {duration(runtime)}
                  </small>
                )}
              </div>
              {needsAudio ? (
                <>
                  <Progress value={t.total ? t.ready / t.total : 0} />
                  <small>
                    {n(t.ready)} / {n(t.total)} {t.total === 1 ? "line" : "lines"} recorded ·{" "}
                    {missing ? n(missing) + " left to record" : "Audio ready"}
                  </small>
                </>
              ) : (
                <small>
                  {chosen.length
                    ? "Script only · No recording or speech charges"
                    : "Select a format to export"}
                </small>
              )}
              {needsAudio && !locked && (
                <RecordingChecks
                  key={JSON.stringify([book.id, revision, scope, chosen])}
                  chapter={scope}
                  formats={chosen}
                  missing={missing}
                />
              )}
            </div>
            {t.flagged > 0 ? (
              <button className="warning banner" onClick={review}>
                <Flag />
                {t.flagged} flagged · Check script
                <ArrowRight />
              </button>
            ) : (
              <span className="success row">
                <CheckCircle2 />
                No lines flagged
              </span>
            )}
            {audit && needsAudio && (
              <div>
                <label className="check">
                  <input
                    type="checkbox"
                    disabled={locked}
                    checked={checking}
                    onChange={(e) => check(e.target.checked)}
                  />
                  Check speech before export
                </label>
                {checking && (
                  <small>
                    Compare the audio with the English script locally. Pause if the checker flags a recording.
                  </small>
                )}
              </div>
            )}
            {needsAudio && missing > 0 && <small>Stop and resume without losing takes.</small>}
            <button className="primary full" disabled={locked || !chosen.length || !t.total} onClick={make}>
              <FileAudio />
              {needsAudio && missing ? "Record & export" : "Export files"}
            </button>
            <div className="between">
              <small className="path">Save to {setup.output}</small>
              {setup.desktop && (
                <button
                  className="link"
                  disabled={locked}
                  onClick={() => api("destination", {}).then(refresh).catch(error)}
                >
                  Change
                </button>
              )}
            </div>
            {audit && !checking && t.ready > 0 && (
              <button disabled={locked} onClick={() => run({ kind: "audit", book: book.id, chapter: scope })}>
                <CheckCircle2 />
                Check recorded speech
              </button>
            )}
          </div>
        </div>
        <div className="panel padded">
          <h3>File formats</h3>
          <div className="formats">
            {formats.map(([id, title, hint]) => (
              <label className={"format " + (chosen.includes(id) ? "on" : "")} key={id}>
                <input
                  type="checkbox"
                  disabled={locked}
                  checked={chosen.includes(id)}
                  onChange={() => toggle(id)}
                />
                <span>
                  <strong>{title}</strong>
                  <small>{hint}</small>
                </span>
              </label>
            ))}
          </div>
        </div>
      </div>
      {book.exports.length > 0 && (
        <>
          <h3 className="subhead row">
            <FolderOpen />
            Recent exports
          </h3>
          <div className="panel">
            {book.exports.map((ex) => (
              <div className="connection" key={ex.id}>
                <div className="grow">
                  <strong>{ex.name}</strong>
                  <p>{JSON.parse(ex.files).length} files</p>
                </div>
                <OpenFolder id={ex.id} />
              </div>
            ))}
          </div>
        </>
      )}
      {details && <BookSettings close={() => show(false)} />}
    </>
  )
}
