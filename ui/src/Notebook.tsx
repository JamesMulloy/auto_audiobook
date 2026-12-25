import { useEffect, useRef, useState } from "react"
import { BookOpen, Copy, NotebookPen, Pencil, Plus, Search, Trash2 } from "lucide-react"
import { api, Avatar, Empty, Field, Modal, useApp, useBook, useLoad } from "./core"
import "./notebook.css"

type Entry = {
  id: string
  book: string
  actor: string
  title: string
  body: string
  updated: number
}
type Draft = Pick<Entry, "title" | "body" | "actor"> & { original?: Entry }

function productionBrief(title: string, entries: Entry[], name: (actor: string) => string) {
  const groups = new Map<string, string[]>([["", []]])
  for (const { actor, title, body } of entries) {
    const group = groups.get(actor) ?? []
    group.push(`### ${title}\n\n${body}`)
    groups.set(actor, group)
  }
  const sections = [`# ${title} — Production notes`]
  for (const [actor, notes] of groups) {
    if (notes.length) sections.push(`## ${name(actor)}`, ...notes)
  }
  return sections.join("\n\n")
}

function changed(original: Entry, notes: Entry[]) {
  const latest = notes.find((item) => item.id === original.id)
  return (
    !latest ||
    latest.title !== original.title ||
    latest.body !== original.body ||
    latest.actor !== original.actor
  )
}

export function Notebook() {
  const book = useBook()
  const { revision, busy, note } = useApp()
  const path = "books/" + book.id + "/notes"
  const draftKey = "folio:note:" + book.id
  const [reload, retry] = useState(0)
  const result = useLoad(async () => {
    try {
      const notes = await api<Entry[]>(path)
      return { notes: notes.sort((a, b) => b.updated - a.updated), revision, reload }
    } catch (reason) {
      return { error: String(reason), revision, reload }
    }
  }, [path, revision, reload])
  const notes = result?.notes
  const ready = !!notes && result.revision === revision && result.reload === reload
  const [query, search] = useState("")
  const [scope, filter] = useState("*")
  const [draft, edit] = useState<Draft | undefined>(() => {
    try {
      const saved = sessionStorage.getItem(draftKey)
      return saved ? JSON.parse(saved) : undefined
    } catch {
      return undefined
    }
  })
  const [removing, confirm] = useState<Entry>()
  const [saving, setSaving] = useState(false)
  const [manualCopy, setManualCopy] = useState("")
  const copyField = useRef<HTMLTextAreaElement>(null)
  const [failure, setFailure] = useState("")
  useEffect(() => {
    if (manualCopy) copyField.current?.select()
  }, [manualCopy])
  useEffect(() => {
    try {
      if (draft) sessionStorage.setItem(draftKey, JSON.stringify(draft))
      else sessionStorage.removeItem(draftKey)
    } catch {
      // The in-memory draft still survives assistant refreshes if storage is unavailable.
    }
  }, [draft, draftKey])

  const actors = new Map(book.actors.map((a) => [a.id, a.name]))
  const name = (actor: string) => (actor ? actors.get(actor) || "Former cast member" : "Whole book")
  const actorOptions = book.actors.map((a) => (
    <option key={a.id} value={a.id}>
      {a.name}
    </option>
  ))
  const term = query.trim().toLowerCase()
  const visible = notes?.filter(
    (item) =>
      (scope === "*" || item.actor === scope) &&
      [item.title, item.body, name(item.actor)].some((text) => text.toLowerCase().includes(term)),
  )
  const conflict = notes && draft?.original && changed(draft.original, notes)
  const staleDelete = notes && removing && changed(removing, notes)
  const missingActor = draft?.actor && !actors.has(draft.actor)
  const locked = busy || saving || !ready
  async function copyNotes() {
    if (!ready || !visible?.length) return
    const text = productionBrief(book.title, visible, name)
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      setManualCopy(text)
      return
    }
    note(`Copied ${visible.length} ${visible.length === 1 ? "note" : "notes"} as Markdown.`)
  }
  function clearFilters() {
    search("")
    filter("*")
  }
  function close() {
    if (saving) return
    edit(undefined)
    confirm(undefined)
    setFailure("")
  }
  async function submit() {
    if (locked || staleDelete) return
    setSaving(true)
    setFailure("")
    try {
      if (removing) {
        await api(path + "/" + encodeURIComponent(removing.id), undefined, "DELETE")
        note("Note deleted.")
      } else if (draft) {
        const saved = await api<Entry>(path, {
          title: draft.title.trim(),
          body: draft.body.trim(),
          actor: draft.actor,
          note_id: conflict ? "" : draft.original?.id || "",
        })
        if (scope !== "*" && saved.actor !== scope) filter("*")
        search("")
        note("Note saved.")
      }
      close()
      retry((value) => value + 1)
    } catch (reason) {
      setFailure(reason instanceof Error ? reason.message : String(reason))
    } finally {
      setSaving(false)
    }
  }
  const feedback = result?.error ? (
    <div className="well between">
      <span role="alert">Couldn’t load notes. {result.error}</span>
      <button type="button" onClick={() => retry((value) => value + 1)}>
        Retry
      </button>
    </div>
  ) : failure ? (
    <p role="alert" className="accent">
      {failure}
    </p>
  ) : busy ? (
    <p>Wait for the current job to finish before making changes.</p>
  ) : null

  return (
    <>
      <header>
        <div>
          <h1>Notebook</h1>
          <p>
            Keep character details and production decisions here for you and your assistant to use across
            chats.
          </p>
        </div>
        <button
          className="primary"
          disabled={locked}
          onClick={() => edit({ title: "", body: "", actor: actors.has(scope) ? scope : "" })}
        >
          <Plus /> Add note
        </button>
      </header>
      {!result ? (
        <div className="loading" role="status">
          Loading notes…
        </div>
      ) : !notes ? (
        feedback
      ) : !notes.length ? (
        <div className="panel notebook-empty">
          <Empty>
            <span>
              <NotebookPen />
            </span>
            <h3>What should you remember?</h3>
            <p>
              Add a note for the whole book or a cast member. Try a detail like “Mara speaks more slowly when
              she’s nervous.”
            </p>
          </Empty>
        </div>
      ) : (
        <>
          <div className="row wrap view-header notebook-tools">
            <label className="search">
              <Search />
              <input
                type="search"
                aria-label="Search notes"
                placeholder="Search notes"
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <select
              className="compact"
              aria-label="Filter by cast member"
              value={scope}
              onChange={(e) => filter(e.target.value)}
            >
              <option value="*">All notes</option>
              <option value="">Whole book</option>
              {actorOptions}
              {scope && scope !== "*" && !actors.has(scope) && (
                <option value={scope}>Former cast member</option>
              )}
            </select>
            <div className="row notebook-copy">
              <small role="status" id="notebook-count">
                {visible?.length} of {notes.length} {notes.length === 1 ? "note" : "notes"} shown
              </small>
              <button
                type="button"
                className="small"
                aria-describedby="notebook-count"
                title="Copy the notes shown as Markdown, grouped by cast member"
                disabled={!ready || !visible?.length}
                onClick={copyNotes}
              >
                <Copy /> Copy notes
              </button>
            </div>
          </div>
          {visible?.length ? (
            <div className="notebook-grid">
              {visible.map((item) => (
                <NoteCard
                  key={item.id}
                  item={item}
                  label={name(item.actor)}
                  locked={locked}
                  onEdit={() =>
                    edit({ title: item.title, body: item.body, actor: item.actor, original: item })
                  }
                  onDelete={() => confirm(item)}
                />
              ))}
            </div>
          ) : (
            <Empty>
              <Search />
              <h3>No matching notes</h3>
              <button onClick={clearFilters}>Clear filters</button>
            </Empty>
          )}
        </>
      )}
      {manualCopy && (
        <Modal
          title="Copy notes as Markdown"
          subtitle="Clipboard access is unavailable. Select the text and use your device’s Copy command."
          close={() => setManualCopy("")}
          wide
        >
          <textarea
            ref={copyField}
            readOnly
            aria-label="Production notes in Markdown"
            rows={12}
            value={manualCopy}
          />
          <div className="actions">
            <button type="button" onClick={() => setManualCopy("")}>
              Done
            </button>
          </div>
        </Modal>
      )}
      {draft && (
        <Modal title={draft.original ? "Edit note" : "Add note"} close={close} wide>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              void submit()
            }}
            className="notebook-form"
          >
            <Field label="Title">
              <input
                required
                autoFocus
                disabled={saving}
                maxLength={120}
                value={draft.title}
                placeholder="Give your note a title"
                onChange={(e) => edit({ ...draft, title: e.target.value })}
              />
            </Field>
            <Field label="Cast member">
              <select
                disabled={saving}
                aria-label="Cast member"
                value={draft.actor}
                onChange={(e) => edit({ ...draft, actor: e.target.value })}
              >
                <option value="">Whole book</option>
                {actorOptions}
                {missingActor && (
                  <option disabled aria-label="Cast member" value={draft.actor}>
                    Former cast member
                  </option>
                )}
              </select>
            </Field>
            <div>
              <Field label="Note">
                <textarea
                  required
                  disabled={saving}
                  rows={7}
                  maxLength={4000}
                  value={draft.body}
                  placeholder="What should you and your assistant keep in mind?"
                  onChange={(e) => edit({ ...draft, body: e.target.value })}
                />
              </Field>
              <small>{draft.body.length.toLocaleString()} / 4,000</small>
            </div>
            {missingActor && <p role="alert">Choose another cast member or Whole book to save.</p>}
            {conflict && (
              <p role="alert">
                This note changed or was deleted while you were editing. Save your draft as a new note to keep
                both versions.
              </p>
            )}
            {feedback}
            <div className="actions">
              <button type="button" disabled={saving} onClick={close}>
                Cancel
              </button>
              <button
                className="primary"
                disabled={
                  locked ||
                  !!missingActor ||
                  !draft.title.trim() ||
                  !draft.body.trim() ||
                  draft.title.length > 120 ||
                  draft.body.length > 4000
                }
              >
                {saving ? "Saving…" : conflict ? "Save as new note" : "Save note"}
              </button>
            </div>
          </form>
        </Modal>
      )}
      {removing && (
        <Modal title="Delete note?" close={close}>
          <p className="notebook-delete">“{removing.title}” will be permanently removed from this book.</p>
          {staleDelete && (
            <p role="alert">This note changed or was deleted. Close this dialog to review your notebook.</p>
          )}
          {feedback}
          <div className="actions">
            <button disabled={saving} onClick={close}>
              Cancel
            </button>
            <button className="danger" disabled={locked || staleDelete} onClick={submit}>
              <Trash2 /> {saving ? "Deleting…" : "Delete note"}
            </button>
          </div>
        </Modal>
      )}
    </>
  )
}

function NoteCard({
  item,
  label,
  locked,
  onEdit,
  onDelete,
}: {
  item: Entry
  label: string
  locked: boolean
  onEdit: () => void
  onDelete: () => void
}) {
  const [expanded, expand] = useState(false)
  const date = new Date(item.updated * 1000)
  const body = useRef<HTMLParagraphElement>(null)
  const [clipped, setClipped] = useState(false)
  useEffect(() => {
    const element = body.current!
    if (expanded) return
    const observer = new ResizeObserver(() => setClipped(element.scrollHeight > element.clientHeight))
    observer.observe(element)
    return () => observer.disconnect()
  }, [expanded, item.body])
  return (
    <article className="panel notebook-card">
      <div className="between">
        <div className="row">
          {item.actor ? (
            <Avatar name={label} />
          ) : (
            <span className="avatar tone0">
              <BookOpen />
            </span>
          )}
          <strong>{label}</strong>
        </div>
        <small title={date.toLocaleString()}>
          {date.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" })}
        </small>
      </div>
      <h3>{item.title}</h3>
      <p ref={body} className={!expanded ? "preview-body" : undefined}>
        {item.body}
      </p>
      <div className="row">
        {(expanded || clipped) && (
          <button className="link" aria-expanded={expanded} onClick={() => expand(!expanded)}>
            {expanded ? "Show less" : "Read more"}
          </button>
        )}
        <button className="small ghost" disabled={locked} onClick={onEdit}>
          <Pencil /> Edit
        </button>
        <button
          className="small icon ghost danger"
          aria-label={"Delete " + item.title}
          title="Delete note"
          disabled={locked}
          onClick={onDelete}
        >
          <Trash2 />
        </button>
      </div>
    </article>
  )
}
