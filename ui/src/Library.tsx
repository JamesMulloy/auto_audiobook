import { useRef, useState } from "react"
import {
  Plus,
  ArrowRight,
  FileUp,
  BookOpen,
  PencilLine,
  Archive,
  ArchiveRestore,
  Mic2,
  Headphones,
  CheckCircle2,
  FileText,
} from "lucide-react"
import {
  api,
  useApp,
  useLoad,
  media,
  localVoiceCount,
  type ShelfBook,
  type Summary,
  Modal,
  Field,
  Loading,
  Progress,
  Empty,
  qs,
  n,
} from "./core"
import Coast from "./Coast"
import { BlindAudition } from "./Audition"

const profiles: Record<string, string> = {
  fiction: "Fiction",
  fantasy: "Epic fantasy",
  scifi: "Science fiction",
  firstperson: "First person",
  detective: "Mystery",
  letters: "Letters & diaries",
  drama: "Script or play",
  nonfiction: "Nonfiction",
  poetry: "Poetry",
  experimental: "Experimental",
}
export function Cover({ book }: { book: Summary }) {
  return (
    <span className={"cover tone" + (book.title.charCodeAt(0) % 6)}>
      {book.cover ? (
        <img src={media(book.cover)} alt="" />
      ) : book.author === "Folio · Sample story" ? (
        <Coast />
      ) : (
        <>
          <span className="rings" />
          <span className="bookname">{book.title}</span>
          <BookOpen />
        </>
      )}
    </span>
  )
}
export function Library() {
  const { revision, open, upload, navigate, setup, busy, error, stop } = useApp()
  const [audition, compare] = useState(false)
  const canCompare = setup.voices.filter((v) => v.available).length >= 2
  function auditionVoices() {
    stop()
    compare(true)
  }
  const [archived, setArchive] = useState(false),
    [add, setAdd] = useState(false),
    [file, setFile] = useState<File>(),
    [drag, setDrag] = useState(false),
    [query, setQuery] = useState("")
  const shelf = useLoad(() => api<ShelfBook[]>("library" + qs({ archived })), [revision, archived])
  const pick = useRef<HTMLInputElement>(null)
  const show = (file?: File) => {
    setFile(file)
    setAdd(true)
  }
  const example = () => {
    const form = new FormData()
    form.set("demo", "true")
    upload(form)
  }
  const local = localVoiceCount(setup.voices)
  const shown = shelf?.filter((b) =>
    (b.title + " " + b.author + " " + b.series).toLowerCase().includes(query.toLowerCase()),
  )
  return (
    <div
      className={"libraryPage " + (drag ? "dragging" : "")}
      onDragOver={(e) => {
        e.preventDefault()
        setDrag(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false)
      }}
      onDrop={(e) => {
        e.preventDefault()
        setDrag(false)
        if (!busy && e.dataTransfer.files.length) show(e.dataTransfer.files[0])
      }}
    >
      <input
        type="file"
        ref={pick}
        hidden
        accept=".epub,.pdf,.docx,.txt,.md,.markdown"
        onChange={(e) => {
          if (e.target.files?.length) show(e.target.files[0])
          e.target.value = ""
        }}
      />
      <header>
        <div>
          <div className="eyebrow accent">Audiobook studio</div>
          <h1>{archived ? "Archived books" : "Library"}</h1>
        </div>
        <div className="row">
          {!!shelf?.length && !archived && canCompare && (
            <button disabled={busy} onClick={auditionVoices}>
              <Headphones />
              Compare voices
            </button>
          )}
          {(archived || !!shelf?.length) && (
            <button
              className="ghost"
              onClick={() => {
                setArchive(!archived)
                setQuery("")
              }}
            >
              {archived ? <BookOpen /> : <Archive />}
              {archived ? "Library" : "Archive"}
            </button>
          )}
          {!archived && (
            <button className="primary" disabled={busy} onClick={() => show()}>
              <Plus />
              New book
            </button>
          )}
        </div>
      </header>
      {!shelf ? (
        <Loading />
      ) : shelf.length || archived ? (
        <>
          <div className="between view-header">
            <span className="muted">
              {n(shelf.length)} book{shelf.length === 1 ? "" : "s"}
            </span>
            {shelf.length > 3 && (
              <input
                className="compact"
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search books"
              />
            )}
          </div>
          <div className="shelf">
            {shown?.map((b) => (
              <button key={b.id} className="shelf-card panel" onClick={() => open(b.id).catch(error)}>
                <Cover book={b} />
                <div className="grow">
                  <h3>{b.title}</h3>
                  <p>{b.author || "Author not set"}</p>
                  <small>
                    {b.chapters} chapter{b.chapters !== 1 ? "s" : ""} ·{" "}
                    {b.ready === b.total ? "Recorded" : Math.floor((b.ready / b.total) * 100) + "% recorded"}
                  </small>
                  <Progress value={b.ready / b.total} />
                </div>
                <ArrowRight />
              </button>
            ))}
          </div>
          {!shown?.length && (
            <Empty>{archived ? "Archived books will appear here." : "No books match your search."}</Empty>
          )}
          {!archived && (
            <button className="addmore" disabled={busy} onClick={() => pick.current?.click()}>
              <FileUp />
              Drop another book here or select a file
            </button>
          )}
        </>
      ) : (
        <>
          <div className="welcome">
            <div className="dropbox">
              <div className="upload-icon">
                <FileUp />
              </div>
              <h2>Add a book</h2>
              <p>Drop your book here. Folio finds the chapters and assigns voices automatically.</p>
              <button className="primary" disabled={busy} onClick={() => pick.current?.click()}>
                Choose a file
              </button>
              <button className="link" disabled={busy} onClick={() => show()}>
                <PencilLine />
                Paste text
              </button>
              <small>EPUB, PDF, DOCX, TXT or Markdown</small>
            </div>
            <div className="sample">
              <Coast />
              <div className="sampleText">
                <span className="eyebrow">
                  <Headphones />
                  Sample story
                </span>
                <h2>The Lightkeeper’s Map</h2>
                <p>2 chapters · 3 voices · About a minute</p>
                <button onClick={example} disabled={busy}>
                  Try the sample
                  <ArrowRight />
                </button>
              </div>
            </div>
          </div>
          <h3 className="subhead">Find a narrator</h3>
          <div className="setup-cards">
            <button disabled={busy || !canCompare} onClick={auditionVoices}>
              <Headphones />
              <div className="grow">
                <strong>Compare voices</strong>
                <p>Hear the same paragraph twice and pick a favorite.</p>
              </div>
              <ArrowRight />
            </button>
            <button onClick={() => navigate("Voices")}>
              <Mic2 />
              <div className="grow">
                <strong>{local ? local + " local voices ready" : "Set up voices"}</strong>
                <p>Listen to the cast or design your own.</p>
              </div>
              <ArrowRight />
            </button>
          </div>
          <button className="link archiveLink" onClick={() => setArchive(true)}>
            Archived books
          </button>
        </>
      )}
      {add && <NewBook initial={file} close={() => setAdd(false)} />}
      {audition && <BlindAudition close={() => compare(false)} />}
    </div>
  )
}
function NewBook({ initial, close }: { initial?: File; close: () => void }) {
  const { upload, busy } = useApp()
  const [file, setFile] = useState(initial),
    [mode, setMode] = useState(initial ? "file" : "paste")
  return (
    <Modal
      title="New book"
      subtitle="Your book stays on this PC unless you choose an online service."
      close={close}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          const f = new FormData(e.currentTarget)
          if (mode === "file" && file) f.set("file", file)
          if (mode === "paste") {
            if (!String(f.get("title")).trim()) {
              const words = String(f.get("text")).trim().split(/\s+/, 7).join(" ")
              f.set("title", words.slice(0, 70) || "Pasted text")
            }
            f.set("file", new Blob([String(f.get("text"))], { type: "text/plain" }), "Pasted text.txt")
            f.delete("text")
          }
          upload(f)
          close()
        }}
      >
        <div className="tabs">
          {["file", "paste"].map((m) => (
            <button type="button" key={m} className={mode === m ? "selected" : ""} onClick={() => setMode(m)}>
              {m === "file" ? (
                <>
                  <FileText />
                  Book file
                </>
              ) : (
                <>
                  <PencilLine />
                  Paste text
                </>
              )}
            </button>
          ))}
        </div>
        {mode === "file" ? (
          <label className="filebox">
            {file ? (
              <>
                <CheckCircle2 />
                {file.name}
              </>
            ) : (
              <>
                <FileUp />
                Select EPUB, PDF, DOCX, TXT or Markdown
              </>
            )}
            <input
              type="file"
              className="sr"
              accept=".epub,.pdf,.docx,.txt,.md,.markdown"
              onChange={(e) => setFile(e.target.files?.[0])}
            />
          </label>
        ) : (
          <Field label="Book text">
            <textarea name="text" placeholder="Chapter One…" rows={6} required />
          </Field>
        )}
        <Field label="Title">
          <input
            name="title"
            placeholder={mode === "file" ? "Use the book’s title" : "Use the first few words"}
          />
        </Field>
        <details className="importOptions">
          <summary>Book details and reading style</summary>
          <div className="stack">
            <div className="two">
              <Field label="Author">
                <input name="author" placeholder="Optional" />
              </Field>
              <Field label="Series" hint="Reuse the cast across books.">
                <input name="series" placeholder="Optional" />
              </Field>
            </div>
            <Field label="Reading style">
              <select name="profile">
                {Object.entries(profiles).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </Field>
            <label className="check">
              <input type="checkbox" name="paragraphs" value="true" defaultChecked />
              Read short paragraphs in one take for smoother narration
            </label>
          </div>
        </details>
        <div className="actions">
          <button type="button" onClick={close}>
            Cancel
          </button>
          <button className="primary" disabled={busy || (mode === "file" && !file)}>
            Create book
            <ArrowRight />
          </button>
        </div>
      </form>
    </Modal>
  )
}
export function BookSettings({ close }: { close: () => void }) {
  const { book: b, refresh, navigate, error, busy } = useApp(),
    book = b!
  const [file, set] = useState<File>()
  async function archive() {
    await api("books/" + book.id + "/archive" + qs({ archived: !book.archived }), {})
    close()
    navigate("Library")
  }
  async function save(form: FormData) {
    await api("books/" + book.id, Object.fromEntries(form), "PUT")
    if (file) {
      const body = new FormData()
      body.set("file", file)
      await api("books/" + book.id + "/cover", body)
    }
    await refresh()
    close()
  }
  return (
    <Modal title="Book details" close={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          save(new FormData(e.currentTarget)).catch(error)
        }}
      >
        <div className="row">
          <Cover book={book} />
          <label className="filebox grow">
            <FileUp />
            {file?.name || "Choose a cover image"}
            <input
              className="sr"
              type="file"
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => set(e.target.files?.[0])}
            />
          </label>
        </div>
        <Field label="Title">
          <input name="title" required defaultValue={book.title} />
        </Field>
        <Field label="Author">
          <input name="author" defaultValue={book.author} />
        </Field>
        <div className="two">
          <Field label="Series">
            <input name="series" defaultValue={book.series} />
          </Field>
          <Field label="Language">
            <input name="language" required defaultValue={book.language} />
          </Field>
        </div>
        <small>Changing language or series clears unlocked recordings. Mesmer voices read English.</small>
        <div className="actions">
          <button type="button" className="ghost push" disabled={busy} onClick={() => archive().catch(error)}>
            {book.archived ? (
              <>
                <ArchiveRestore />
                Restore
              </>
            ) : (
              <>
                <Archive />
                Archive book
              </>
            )}
          </button>
          <button className="primary" disabled={busy}>
            Save details
          </button>
        </div>
      </form>
    </Modal>
  )
}
