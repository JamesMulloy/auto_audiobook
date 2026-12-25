import { useState } from "react"
import { FileAudio, Flag, FolderOpen, Settings2, ArrowRight, CheckCircle2, Clock3 } from "lucide-react"
import { api, useBook, useApp, stats, n, duration, Progress, OpenFolder, suggestSpeechCheck } from "./core"
import { BookSettings, Cover } from "./Library"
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
export function Finish() {
  const book = useBook(),
    { navigate, busy, run, setup, refresh, error } = useApp()
  const storageKey = "export." + book.id
  const saved = JSON.parse(sessionStorage.getItem(storageKey) || "{}")
  const [scope, set] = useState<string>(saved.scope || ""),
    [chosen, choose] = useState<string[]>(saved.formats || ["m4b"]),
    [details, show] = useState(false)
  const audit = setup.audit && book.language.toLowerCase() === "english"
  const [checking, check] = useState<boolean>(saved.check_speech ?? suggestSpeechCheck(book))
  function review() {
    sessionStorage.setItem("review." + book.id, "1")
    navigate("Script")
  }
  function make() {
    const params = { check_speech: audit && checking, formats: chosen, scope }
    sessionStorage.setItem(storageKey, JSON.stringify(params))
    run({ kind: "export", book: book.id, chapter: scope, ...params })
  }
  const list = book.chapters.filter((c) => !scope || c.id === scope),
    t = stats(list),
    needsAudio = chosen.some((f) => !["csv", "json"].includes(f)),
    missing = t.total - t.ready
  const toggle = (id: string) =>
    choose(chosen.includes(id) ? chosen.filter((k) => k !== id) : [...chosen, id])
  return (
    <>
      <header>
        <div>
          <h1>Make audiobook</h1>
          <p>Folio records missing lines, balances the volume and saves a new folder.</p>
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
              <button className="icon ghost" aria-label="Book details" onClick={() => show(true)}>
                <Settings2 />
              </button>
            </div>
            <select aria-label="Export selection" value={scope} onChange={(e) => set(e.target.value)}>
              <option value="">Entire book · {book.chapters.length} chapters</option>
              {book.chapters.map((c) => (
                <option value={c.id} key={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
            <div className="between">
              <small>
                {n(t.ready)} / {n(t.total)} lines recorded
              </small>
              <small className="row">
                <Clock3 />
                {missing ? "~" + duration(t.chars / 14) : duration(t.seconds)}
              </small>
            </div>
            <Progress value={t.ready / t.total} />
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
                  <input type="checkbox" checked={checking} onChange={(e) => check(e.target.checked)} />
                  Check speech before export
                </label>
                {checking && (
                  <small>
                    Compare the audio with the English script locally. Pause if the checker flags a recording.
                  </small>
                )}
              </div>
            )}
            <small>
              {needsAudio && missing
                ? "Keeps existing takes. Stop at any time and resume by making the audiobook again."
                : "Your existing takes won’t be replaced."}
            </small>
            <button className="primary full" disabled={busy || !chosen.length} onClick={make}>
              <FileAudio />
              {needsAudio && missing ? "Record & export" : "Export files"}
            </button>
            <div className="between">
              <small className="path">Save to {setup.output}</small>
              {setup.desktop && (
                <button
                  className="link"
                  disabled={busy}
                  onClick={() => api("destination", {}).then(refresh).catch(error)}
                >
                  Change
                </button>
              )}
            </div>
            {audit && !checking && t.ready > 0 && (
              <button disabled={busy} onClick={() => run({ kind: "audit", book: book.id, chapter: scope })}>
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
                <input type="checkbox" checked={chosen.includes(id)} onChange={() => toggle(id)} />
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
