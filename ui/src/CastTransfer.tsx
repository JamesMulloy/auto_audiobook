import { useEffect, useState } from "react"
import { Copy } from "lucide-react"
import { api, Field, Modal, n, qs, useApp, useBook, type ShelfBook } from "./core"
import "./transfer.css"

type Performance = { voice: string; rate: number; direction: string }
type Role = Performance & {
  actor: string
  name: string
  source_name: string
  current: Performance
  affected: number
  source_actor: string
}
type Preview = { roles: Role[]; skipped: number }

export function CastTransfer() {
  const book = useBook()
  const [destination, setDestination] = useState("")
  return (
    <>
      <button type="button" className="small" onClick={() => setDestination(book.id)}>
        <Copy /> Reuse cast
      </button>
      {destination === book.id && <TransferDialog close={() => setDestination("")} />}
    </>
  )
}

function TransferDialog({ close }: { close: () => void }) {
  const book = useBook()
  const { setup, busy, refresh, note, error } = useApp()
  const [books, setBooks] = useState<ShelfBook[]>()
  const [source, setSource] = useState("")
  const [preview, setPreview] = useState<Preview>()
  const [selected, setSelected] = useState(new Set<string>())
  const [saving, setSaving] = useState(false)
  const [failure, setFailure] = useState("")
  const [attempt, retry] = useState(0)
  const path = "books/" + book.id + "/transfer"

  useEffect(() => {
    let current = true
    async function load() {
      if (!source) {
        const library = await api<ShelfBook[]>("library")
        if (current) setBooks(library.filter((b) => !b.archived && b.id !== book.id))
      } else {
        const data = await api<Preview>(path + qs({ source }))
        if (!current) return
        setPreview(data)
        setSelected(new Set(data.roles.map((role) => role.actor)))
      }
    }
    load().catch((reason) => {
      if (current) setFailure(reason instanceof Error ? reason.message : String(reason))
    })
    return () => {
      current = false
    }
  }, [book.id, path, source, attempt])

  const voices = new Map(setup.voices.map((voice) => [voice.id, voice.name]))
  const roles = preview?.roles.filter((role) => selected.has(role.actor)) ?? []
  const affected = roles.reduce((sum, role) => sum + role.affected, 0)

  async function apply() {
    if (busy || saving || !roles.length) return
    setSaving(true)
    let changed: number
    try {
      const result = await api<{ changed: number }>(path, {
        source,
        actors: roles.map((role) => role.actor),
        roles,
      })
      changed = result.changed
    } catch (reason) {
      setSaving(false)
      setPreview(undefined)
      setFailure(reason instanceof Error ? reason.message : String(reason))
      return
    }
    close()
    try {
      await refresh()
      note(`Updated ${n(changed)} ${changed === 1 ? "role" : "roles"}. Locked takes were kept.`)
    } catch (reason) {
      error("Cast saved, but the view could not refresh. " + String(reason))
    }
  }

  return (
    <Modal
      wide
      title="Reuse cast"
      subtitle={`Copy voices, speed and direction to “${book.title}”.`}
      close={() => !saving && close()}
    >
      {books?.length === 0 ? (
        <p>No other active books in your library.</p>
      ) : books ? (
        <Field label="Source book">
          <select
            disabled={saving}
            value={source}
            onChange={(e) => {
              setPreview(undefined)
              setFailure("")
              setSource(e.target.value)
            }}
          >
            <option value="" disabled>
              Choose a book
            </option>
            {books.map((b) => (
              <option key={b.id} value={b.id}>
                {b.title}
                {b.author && " · " + b.author}
              </option>
            ))}
          </select>
        </Field>
      ) : null}
      {failure ? (
        <div role="alert" className="well between wrap">
          {failure}
          <button
            className="small"
            onClick={() => {
              setFailure("")
              retry(attempt + 1)
            }}
          >
            {source ? "Reload preview" : "Try again"}
          </button>
        </div>
      ) : !books || (source && !preview) ? (
        <p role="status">{source ? "Matching roles…" : "Loading books…"}</p>
      ) : null}
      {preview &&
        (preview.roles.length ? (
          <>
            <div className="between">
              <strong>
                {n(roles.length)} of {n(preview.roles.length)} selected
              </strong>
              <button
                className="link"
                disabled={saving}
                onClick={() =>
                  setSelected(
                    new Set(roles.length === preview.roles.length ? [] : preview.roles.map((r) => r.actor)),
                  )
                }
              >
                {roles.length === preview.roles.length ? "Clear selection" : "Select all"}
              </button>
            </div>
            <div className="transfer-list">
              {preview.roles.map((role) => {
                return (
                  <label className="transfer-role" key={role.actor}>
                    <input
                      type="checkbox"
                      aria-label={role.name}
                      disabled={saving}
                      checked={selected.has(role.actor)}
                      onChange={(e) => {
                        const next = new Set(selected)
                        if (e.target.checked) next.add(role.actor)
                        else next.delete(role.actor)
                        setSelected(next)
                      }}
                    />
                    <span className="grow">
                      <span className="between wrap">
                        <strong>
                          {role.name}
                          {role.source_name !== role.name && <small> from {role.source_name}</small>}
                        </strong>
                        <small>
                          {n(role.affected)} unlocked {role.affected === 1 ? "take" : "takes"}
                        </small>
                      </span>
                      <span className="transfer-settings">
                        {[role.current, role].map((item, i) => (
                          <span key={i}>
                            <small>{i ? "Proposed" : "Current"}</small>
                            {item ? (
                              <>
                                {voices.get(item.voice) || item.voice || "No voice"} · {item.rate}×
                                <small>{item.direction || "No direction"}</small>
                              </>
                            ) : (
                              "Unavailable"
                            )}
                          </span>
                        ))}
                      </span>
                    </span>
                  </label>
                )
              })}
            </div>
            <div className="well" role="status">
              <strong>
                {n(affected)} unlocked {affected === 1 ? "take needs" : "takes need"} re-recording.
              </strong>{" "}
              Locked takes stay as recorded.
            </div>
          </>
        ) : (
          <p role="status">No matching roles need changes.</p>
        ))}
      {!!preview?.skipped && (
        <small>
          {n(preview.skipped)} {preview.skipped === 1 ? "role" : "roles"} skipped.
        </small>
      )}
      <div className="actions">
        <button disabled={saving} onClick={close}>
          Cancel
        </button>
        <button className="primary" disabled={busy || saving || !roles.length} onClick={apply}>
          {saving ? "Applying…" : "Apply cast"}
        </button>
      </div>
    </Modal>
  )
}
