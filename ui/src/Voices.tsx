import { useEffect, useLayoutEffect, useRef, useState, type ComponentProps } from "react"
import {
  Plus,
  ArrowRight,
  FileUp,
  Play,
  Mic2,
  Sparkles,
  Trash2,
  Pencil,
  BookOpen,
  Search,
  Check,
  Headphones,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  BookSearch,
} from "lucide-react"
import "./terms.css"
import { BlindAudition } from "./Audition"
import { CastTransfer } from "./CastTransfer"
import {
  api,
  useApp,
  useBook,
  useLoad,
  n,
  qs,
  engine,
  Avatar,
  VoiceSelect,
  Field,
  Empty,
  Modal,
  Preview,
  type Actor,
  type Word,
  type Line,
  type Lines,
} from "./core"

const pageSize = 48
const previewLine = "When the tide turned, the whole town could hear the bell."

function SaveModal({ saving, children, ...props }: ComponentProps<typeof Modal> & { saving: boolean }) {
  const fields = useRef<HTMLFieldSetElement>(null)
  useLayoutEffect(() => {
    if (!saving) return
    // Repeated Escape presses can produce a non-cancelable native close request.
    const dialog = fields.current?.closest("dialog")
    dialog?.setAttribute("closedby", "none")
    return () => dialog?.removeAttribute("closedby")
  }, [saving])
  return (
    <Modal {...props}>
      <fieldset ref={fields} className="stack" disabled={saving}>
        {children}
      </fieldset>
    </Modal>
  )
}

function useDialogSave(close: () => void) {
  const { busy, refresh, error } = useApp()
  const pending = useRef(false)
  const [saving, setSaving] = useState(false)
  function dismiss() {
    if (!pending.current) close()
  }
  async function save<T>(write: () => Promise<T>, onSaved?: (result: T) => void) {
    if (busy || pending.current) return
    pending.current = true
    setSaving(true)
    let result: T
    try {
      result = await write()
    } catch (reason) {
      pending.current = false
      setSaving(false)
      error(reason)
      return
    }
    // A failed refresh must not offer to repeat an already committed write.
    try {
      await refresh()
    } catch (reason) {
      close()
      error(
        "Changes saved, but the view could not refresh. " +
          (reason instanceof Error ? reason.message : String(reason)),
      )
      return
    }
    close()
    onSaved?.(result)
  }
  return { saving, dismiss, save }
}

export function Cast() {
  const book = useBook(),
    { navigate, setup } = useApp()
  const [batch, batchMode] = useState(false)
  const [edit, set] = useState<Actor>(),
    [query, find] = useState(""),
    [filter, setFilter] = useState(""),
    [limit, show] = useState(pageSize)
  const voices = new Map(setup.voices.map((v) => [v.id, v]))
  const counts = new Map<string, number>()
  for (const a of book.actors) counts.set(a.voice, (counts.get(a.voice) || 0) + 1)
  const terms = query.trim().toLowerCase().split(/\s+/)
  const roles = book.actors.filter((a) => {
    const v = voices.get(a.voice)
    if (filter === "missing" && v?.available) return false
    if (filter === "shared" && counts.get(a.voice) === 1) return false
    if (filter === "speaking" && !a.n) return false
    const description = [a.name, a.aliases, v?.name, v && engine(v.engine)].join(" ").toLowerCase()
    return terms.every((term) => description.includes(term))
  })
  return (
    <>
      <header>
        <div>
          <h1>Voice cast</h1>
          <p>
            {book.solo
              ? "Your character voices are saved for full cast mode."
              : "Edit a role to hear its lines and compare voices. Locked takes stay as recorded."}
          </p>
        </div>
        <div className="row">
          <CastTransfer />
          <button onClick={() => batchMode(true)}>Recast all</button>
          <button
            className="primary"
            onClick={() =>
              set({ id: "", name: "", voice: "mesmer:edwin", direction: "", aliases: "", n: 0, rate: 1 })
            }
          >
            <Plus />
            Character
          </button>
        </div>
      </header>
      {book.solo && (
        <div className="well between">
          <span>
            <strong>One voice is on.</strong> The narrator reads every part.
          </span>
          <button className="link" onClick={() => navigate("Overview")}>
            Change on Overview <ArrowRight />
          </button>
        </div>
      )}
      <div className="between view-header wrap">
        <div className="row wrap">
          <label className="search">
            <Search />
            <input
              type="search"
              placeholder="Find a character"
              aria-label="Find a character, alias, voice or engine"
              value={query}
              onChange={(e) => {
                find(e.target.value)
                show(pageSize)
              }}
            />
          </label>
          <select
            className="compact"
            aria-label="Filter roles"
            value={filter}
            onChange={(e) => {
              setFilter(e.target.value)
              show(pageSize)
            }}
          >
            <option value="">All roles</option>
            <option value="speaking">With lines</option>
            <option value="shared">Shared voice</option>
            <option value="missing">Unavailable voice</option>
          </select>
          <small role="status">
            {n(Math.min(roles.length, limit))} of {n(roles.length)} {roles.length === 1 ? "role" : "roles"}
          </small>
        </div>
        <button className="ghost" onClick={() => navigate("Voices")}>
          Explore voices
          <ArrowRight />
        </button>
      </div>
      <div className="cast-list panel">
        {!roles.length && (
          <Empty>
            <h3>No matching roles</h3>
            <button
              onClick={() => {
                find("")
                setFilter("")
                show(pageSize)
              }}
            >
              Clear filters
            </button>
          </Empty>
        )}
        {roles.slice(0, limit).map((a) => {
          const v = voices.get(a.voice)
          return (
            <div className="cast-row" key={a.id}>
              <div className="person">
                <Avatar name={a.name} />
                <div>
                  <strong>{a.name}</strong>
                  <small>
                    {n(a.n)} {a.n === 1 ? "line" : "lines"}
                    {a.aliases ? " · " + a.aliases : ""}
                  </small>
                </div>
              </div>
              <div className="person">
                <Preview voice={a.voice} actor={a.name} />
                <div>
                  <strong>{v?.name || "Missing voice"}</strong>
                  <small>
                    {v
                      ? engine(v.engine) + " · " + (v.available ? v.detail : "Not installed")
                      : "Choose another voice"}
                  </small>
                </div>
              </div>
              <button className="small" onClick={() => set(a)}>
                <Pencil />
                Edit role
              </button>
            </div>
          )
        })}
      </div>
      {roles.length > limit && (
        <button className="full" onClick={() => show(limit + pageSize)}>
          Show more roles
        </button>
      )}
      {batch && <BatchCast close={() => batchMode(false)} />}
      {edit && <ActorForm actor={edit} close={() => set(undefined)} />}
    </>
  )
}
function BatchCast({ close }: { close: () => void }) {
  const book = useBook(),
    { setup, note, busy } = useApp()
  const { saving, dismiss, save } = useDialogSave(close)
  const voices = setup.voices.filter((v) => v.available)
  const [single, mode] = useState(false),
    [selected, select] = useState(voices[0]?.id || ""),
    [keep, keepNarrator] = useState(false)
  const groups = new Map<string, string>()
  const key = (id: string) =>
    id.startsWith("external:") ? id.split(":").slice(0, 2).join(":") : id.split(":")[0]
  for (const v of voices) groups.set(key(v.id), engine(v.engine))
  const [group, choose] = useState(key(selected))
  const pool = voices.filter((v) => key(v.id) === group)
  function apply() {
    void save(
      () =>
        api<number>("books/" + book.id + "/recast", {
          voices: single ? [selected] : pool.map((v) => v.id),
          keep_narrator: keep,
        }),
      (count) => note("Updated " + count + " roles. Locked recordings were kept."),
    )
  }
  return (
    <SaveModal saving={saving} title="Recast this book" close={dismiss}>
      <div className="tabs">
        <button className={!single ? "selected" : ""} onClick={() => mode(false)}>
          Full cast
        </button>
        <button className={single ? "selected" : ""} onClick={() => mode(true)}>
          Single voice
        </button>
      </div>
      {single ? (
        <div className="row">
          <VoiceSelect value={selected} onChange={select} />
          <Preview voice={selected} />
        </div>
      ) : (
        <>
          <Field label="Voice collection">
            <select value={group} onChange={(e) => choose(e.target.value)}>
              {[...groups].map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
          <p>
            Assign these voices in order of speaking frequency, starting with the narrator. When all are used,
            the list repeats.
          </p>
          <div className="well">{pool.map((v) => v.name).join(", ")}</div>
        </>
      )}
      <label className="check">
        <input type="checkbox" checked={keep} onChange={(e) => keepNarrator(e.target.checked)} />
        Keep the current narrator
      </label>
      <p>
        Changed roles lose their unlocked recordings. Locked performances stay in place. No speech is
        generated until you record.
      </p>
      <div className="actions">
        <button onClick={dismiss}>Cancel</button>
        <button className="primary" disabled={busy || !voices.length} onClick={apply}>
          {saving ? "Applying…" : "Apply to book"}
        </button>
      </div>
    </SaveModal>
  )
}
function RolePreview({
  actor,
  draft,
  compare,
}: {
  actor: Actor
  draft: Actor
  compare: (text: string) => void
}) {
  const book = useBook()
  const { busy, setup } = useApp()
  const [query, search] = useState("")
  const [offset, move] = useState(0)
  const [result, loaded] = useState<{ path: string; lines?: Lines }>()
  const path =
    actor.id && actor.n > 0
      ? "books/" + book.id + "/lines" + qs({ actor: actor.name, q: query.trim(), offset, limit: 1 })
      : ""
  useEffect(() => {
    if (!path) return
    let ignore = false
    const timer = window.setTimeout(
      () => {
        api<Lines>(path).then(
          (lines) => {
            if (!ignore) loaded({ path, lines })
          },
          () => {
            if (!ignore) loaded({ path })
          },
        )
      },
      query.trim() ? 200 : 0,
    )
    return () => {
      ignore = true
      window.clearTimeout(timer)
    }
  }, [path, query])
  const current = result?.path === path ? result : undefined
  const line = current?.lines?.items[0]
  const total = current?.lines?.total || 0
  const text = !path ? previewLine : line?.kind === "silence" ? "" : line?.text.trim().slice(0, 300) || ""
  return (
    <div className="well stack">
      {path && actor.n > 1 && (
        <div className="between wrap">
          <label className="search">
            <Search />
            <input
              type="search"
              aria-label="Search this role’s lines"
              placeholder="Find a line"
              value={query}
              onChange={(e) => {
                search(e.target.value)
                move(0)
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter") e.preventDefault()
              }}
            />
          </label>
          <div className="row">
            <button
              type="button"
              className="icon"
              aria-label="Previous line"
              disabled={!offset}
              onClick={() => move(offset - 1)}
            >
              <ChevronLeft />
            </button>
            <small>{current ? n(total ? offset + 1 : 0) + " of " + n(total) : "…"}</small>
            <button
              type="button"
              className="icon"
              aria-label="Next line"
              disabled={offset + 1 >= total}
              onClick={() => move(offset + 1)}
            >
              <ChevronRight />
            </button>
          </div>
        </div>
      )}
      <div aria-live="polite">
        {line && (
          <small>
            {line.title}
            {line.text.trim().length > 300 && " · First 300 characters"}
          </small>
        )}
        <p className="serif">
          {text ||
            (!current
              ? "Loading passage…"
              : !current.lines
                ? "Couldn’t load this passage."
                : !line
                  ? "No matching lines."
                  : "This line is silent.")}
        </p>
      </div>
      <div className="row wrap">
        <Preview
          voice={draft.voice}
          actor={actor.name}
          text={text}
          label={path ? "Hear line" : "Hear sample"}
          data={{ rate: draft.rate, direction: draft.direction, line: line?.id }}
        />
        {setup.voices.filter((v) => v.available).length >= 2 && (
          <button type="button" disabled={busy || !text} onClick={() => compare(text)}>
            <Headphones />
            Compare voices
          </button>
        )}
      </div>
    </div>
  )
}

function ActorForm({ actor: a, close }: { actor: Actor; close: () => void }) {
  const book = useBook(),
    { busy, setup, stop } = useApp()
  const { saving, dismiss, save } = useDialogSave(close)
  const [draft, set] = useState(a),
    [target, merge] = useState(""),
    [audition, compare] = useState("")
  const fixed = ["Narrator", "Unknown"].includes(a.name)
  const saved = book.actors.find((actor) => actor.id === a.id)
  const changed =
    saved && (saved.voice !== draft.voice || saved.rate !== draft.rate || saved.direction !== draft.direction)
  const voice = setup.voices.find((v) => v.id === draft.voice)
  function write() {
    if (target) return api("books/" + book.id + "/merge" + qs({ actor: a.id, target }), {})
    return api("books/" + book.id + "/cast" + qs({ actor: a.id }), draft)
  }
  return (
    <>
      <SaveModal saving={saving} title={a.id ? "Edit role" : "New character"} close={dismiss}>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void save(write)
          }}
        >
          <div className="two">
            <Field label="Name">
              <input
                disabled={fixed}
                required
                value={draft.name}
                onChange={(e) => set({ ...draft, name: e.target.value })}
              />
            </Field>
            <Field label="Aliases" hint="Separate names with commas.">
              <input value={draft.aliases} onChange={(e) => set({ ...draft, aliases: e.target.value })} />
            </Field>
          </div>
          <Field label="Voice">
            <VoiceSelect value={draft.voice} onChange={(voice) => set({ ...draft, voice })} />
          </Field>
          <Field label="Direction" hint="Only voices that support acting instructions use this note.">
            <input
              value={draft.direction}
              onChange={(e) => set({ ...draft, direction: e.target.value })}
              placeholder="Warm and measured, with a dry wit"
            />
          </Field>
          <Field label={"Speaking speed · " + draft.rate.toFixed(2) + "×"}>
            <input
              type="range"
              min=".7"
              max="1.4"
              step=".05"
              value={draft.rate}
              onChange={(e) => set({ ...draft, rate: +e.target.value })}
            />
          </Field>
          <RolePreview
            actor={a}
            draft={draft}
            compare={(text) => {
              stop()
              compare(text)
            }}
          />
          {a.id && !fixed && (
            <details>
              <summary>Merge a duplicate character</summary>
              <Field label="Move all lines, aliases and notes to">
                <select value={target} onChange={(e) => merge(e.target.value)}>
                  <option value="">Keep separate</option>
                  {book.actors
                    .filter((x) => x.id !== a.id && x.name !== "Unknown")
                    .map((x) => (
                      <option key={x.id} value={x.id}>
                        {x.name}
                      </option>
                    ))}
                </select>
              </Field>
              {target && <p>This removes {a.name} as a separate role and cannot be undone.</p>}
            </details>
          )}
          {!target && changed && (!book.solo || a.name === "Narrator") && (
            <small>
              Saving clears {book.solo ? "the whole book’s" : "this role’s"} unlocked takes. Locked takes stay
              as recorded.
            </small>
          )}
          <div className="actions">
            <button type="button" onClick={dismiss}>
              Cancel
            </button>
            <button disabled={busy || (!voice?.available && !target)} className="primary">
              {saving ? "Saving…" : target ? "Merge roles" : "Save role"}
            </button>
          </div>
        </form>
      </SaveModal>
      {audition && (
        <BlindAudition
          initialText={audition}
          close={() => compare("")}
          chooseLabel={"Try as " + (draft.name.trim() || "this character")}
          chooseNarrator={(voice) => {
            set((previous) => ({ ...previous, voice }))
            compare("")
          }}
        />
      )}
    </>
  )
}

export function VoiceLibrary() {
  const { setup, navigate, busy, play, book, stop, refresh, error, note } = useApp()
  const narrator = book?.actors.find((a) => a.name === "Narrator")
  const [group, choose] = useState(""),
    [q, filter] = useState(""),
    [limit, show] = useState(pageSize),
    [mode, open] = useState(""),
    [text, type] = useState(previewLine),
    [draft, cast] = useState<Actor>()
  const available = setup.voices.filter((v) => v.available)
  const terms = q.trim().toLowerCase().split(/\s+/)
  const matches = available.filter((v) => {
    if (group && v.engine !== group) return false
    const description = [v.name, v.detail, engine(v.engine)].join(" ").toLowerCase()
    return terms.every((term) => description.includes(term))
  })
  const preferred = available.find((v) => v.id === setup.preferred_narrator)
  async function resetNarrator() {
    await api("preferred-narrator", { voice: "" })
    await refresh()
    note("New books will use the original narrator. Your existing cast is unchanged.")
  }
  return (
    <>
      <header>
        <div>
          <h1>Voice library</h1>
          <p>Try a voice or compare two readings side by side.</p>
        </div>
        <div className="row">
          <button
            disabled={busy || available.length < 2}
            title={available.length < 2 ? "Add at least two voices to compare them." : undefined}
            onClick={() => {
              stop()
              open("audition")
            }}
          >
            <Headphones />
            Blind audition
          </button>
          <button
            disabled={busy || !setup.clone}
            title={!setup.clone ? "Install Breeze, Fish Audio or Qwen Base first" : ""}
            onClick={() => open("import")}
          >
            <FileUp />
            Import
          </button>
          <button
            disabled={busy || !setup.design}
            title={!setup.design ? "Install Breeze or Qwen VoiceDesign first" : ""}
            className="primary"
            onClick={() => open("design")}
          >
            <Sparkles />
            Design voice
          </button>
        </div>
      </header>
      <div className="panel padded">
        {preferred && (
          <div className="between">
            <span>
              New books use{" "}
              <strong>
                {preferred.name} · {engine(preferred.engine)}
              </strong>
            </span>
            <button className="link" disabled={busy} onClick={() => resetNarrator().catch(error)}>
              Reset narrator
            </button>
          </div>
        )}
        <Field label="Audition text">
          <input value={text} maxLength={300} onChange={(e) => type(e.target.value)} />
        </Field>
      </div>
      <div className="between view-header wrap">
        <div className="row wrap">
          <label className="search">
            <Search />
            <input
              type="search"
              placeholder="Search voices"
              aria-label="Search voices"
              onChange={(e) => {
                filter(e.target.value)
                show(pageSize)
              }}
              value={q}
            />
          </label>
          <select
            aria-label="Voice engine"
            value={group}
            onChange={(e) => {
              choose(e.target.value)
              show(pageSize)
            }}
            className="compact"
          >
            <option value="">All engines</option>
            {[...new Set(available.map((v) => v.engine))].map((g) => (
              <option value={g} key={g}>
                {engine(g)}
              </option>
            ))}
          </select>
          <small role="status">
            {n(Math.min(matches.length, limit))} of {n(matches.length)}{" "}
            {matches.length === 1 ? "voice" : "voices"}
          </small>
        </div>
        <button className="ghost" onClick={() => navigate("Connections")}>
          <Plus />
          Connect a voice model
        </button>
      </div>
      <div className="voices-grid">
        {matches.slice(0, limit).map((v) => (
          <div key={v.id} className="voicecard panel">
            <div className="between">
              <span className="eyebrow">{engine(v.engine)}</span>
              <Preview voice={v.id} text={text} />
            </div>
            <h3>{v.name}</h3>
            <p>{v.detail}</p>
            {v.audio && (
              <button className="link small" onClick={() => play([{ audio: v.audio!, text: v.name }])}>
                <Play />
                Original sample
              </button>
            )}
          </div>
        ))}
      </div>
      {matches.length > limit && (
        <button className="full" onClick={() => show(limit + pageSize)}>
          Show more voices
        </button>
      )}
      {!matches.length && (
        <Empty>
          <h3>{available.length ? "No matching voices" : "No voices available"}</h3>
          {available.length > 0 && (
            <button
              onClick={() => {
                filter("")
                choose("")
                show(pageSize)
              }}
            >
              Clear filters
            </button>
          )}
        </Empty>
      )}
      {(!setup.clone || !setup.design) && (
        <p className="well">
          {!setup.clone && "Import samples with Breeze, Fish Audio or Qwen Base. "}
          {!setup.design && "Design voices with Breeze or Qwen VoiceDesign. "}
          Run Setup narrators.cmd or Setup Qwen.cmd to install a model.
        </p>
      )}
      {mode === "audition" && (
        <BlindAudition
          initialText={text === previewLine ? undefined : text}
          close={() => open("")}
          chooseNarrator={
            narrator &&
            ((voice) => {
              open("")
              cast({ ...narrator, voice })
            })
          }
        />
      )}
      {draft && <ActorForm actor={draft} close={() => cast(undefined)} />}
      {(mode === "import" || mode === "design") && (
        <CreateVoice design={mode === "design"} close={() => open("")} />
      )}
    </>
  )
}

function CreateVoice({ design, close }: { design: boolean; close: () => void }) {
  const { setup, run, error, busy, play } = useApp()
  const { saving, dismiss, save } = useDialogSave(close)
  const [file, select] = useState<File>()
  const designers = setup.design_engines ?? ["qwen"]
  const references = setup.reference_engines ?? ["qwen"]
  const needsTranscript = !references.includes("qwen")
  const withTranscript = references
    .filter((id) => id !== "qwen")
    .map(engine)
    .join(" and ")
  async function submit(data: FormData) {
    if (design) {
      close()
      await run({ kind: "design", ...Object.fromEntries(data), seed: Math.floor(Math.random() * 100000) })
    } else if (file) {
      data.set("file", file)
      await save(
        () => api<{ audio: string; message: string }>("voices", data),
        (result) => play([{ audio: result.audio, text: result.message }]),
      )
    }
  }
  return (
    <SaveModal
      saving={saving}
      title={design ? "Design a voice" : "Import a voice sample"}
      subtitle={
        design
          ? `Create a reusable sample on this PC${designers.length === 1 ? " with " + engine(designers[0]) : ""}.`
          : "Choose a clean recording of one speaker. Only the first 25 seconds are saved on this PC."
      }
      close={dismiss}
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          submit(new FormData(e.currentTarget)).catch(error)
        }}
      >
        <Field label="Voice name">
          <input name="name" required placeholder="e.g. The cartographer" />
        </Field>
        {design ? (
          <>
            {designers.length > 1 ? (
              <Field label="Voice designer">
                <select name="design_engine">
                  {designers.map((id) => (
                    <option key={id} value={id}>
                      {engine(id)}
                    </option>
                  ))}
                </select>
              </Field>
            ) : (
              <input type="hidden" name="design_engine" value={designers[0]} />
            )}
            <Field label="Voice description">
              <textarea
                required
                name="description"
                rows={3}
                placeholder="A thoughtful older woman with a low register and gentle British accent."
              />
            </Field>
            <Field label="Audition script" hint="Keep it under 25 seconds.">
              <textarea
                name="text"
                required
                rows={3}
                defaultValue="Every night I waited for the light to come back. And tonight, at last, it did."
              />
            </Field>
          </>
        ) : (
          <>
            <label className="filebox">
              <FileUp />
              {file?.name || "Choose WAV, MP3 or FLAC"}
              <input
                type="file"
                accept=".wav,.mp3,.flac"
                className="sr"
                onChange={(e) => select(e.target.files?.[0])}
              />
            </label>
            <Field
              label={needsTranscript ? "Exact transcript" : "Exact transcript (optional)"}
              hint={
                withTranscript
                  ? `Type the exact words in the saved clip to use ${withTranscript}.`
                  : "Including the spoken words helps Qwen match the voice."
              }
            >
              <textarea name="transcript" required={needsTranscript} rows={3} />
            </Field>
            <label className="check">
              <input type="checkbox" required /> I have permission to use this voice.
            </label>
          </>
        )}
        <div className="actions">
          <button type="button" onClick={dismiss}>
            Cancel
          </button>
          <button className="primary" disabled={busy || (!design && !file)}>
            <Mic2 />
            {saving ? "Saving…" : design ? "Create & listen" : "Save reference"}
          </button>
        </div>
      </form>
    </SaveModal>
  )
}

type TermPage = {
  total: number
  next_offset: number | null
  terms: { word: string; count: number; reason: string; example: string; chapter: string; line: string }[]
}

function NameFinder({ choose }: { choose: (word: string) => void }) {
  const book = useBook()
  const { revision } = useApp()
  const [offsets, move] = useState([0])
  const [result, show] = useState<TermPage | Error>()
  const offset = offsets.at(-1)!
  useEffect(() => {
    let ignore = false
    show(undefined)
    api<TermPage>("books/" + book.id + "/terms" + qs({ offset })).then(
      (result) => {
        if (ignore) return
        if (offset && !result.terms.length) move([0])
        else show(result)
      },
      (reason) => {
        if (!ignore) show(reason instanceof Error ? reason : new Error(String(reason)))
      },
    )
    return () => {
      ignore = true
    }
  }, [book.id, revision, offsets])
  const page = result instanceof Error ? undefined : result
  const next = page?.next_offset
  const titles = new Map(book.chapters.map((chapter) => [chapter.id, chapter.title]))
  return (
    <section className="panel name-finder" aria-label="Names to check">
      <div className="between wrap">
        <div className="row wrap">
          <strong>Names to check</strong>
          <small role="status">
            {!result && "Looking through this book…"}
            {page &&
              (page.total
                ? `${n(offset + 1)}–${n(offset + page.terms.length)} of ${n(page.total)}`
                : "No new names found.")}
          </small>
        </div>
        <div className="row">
          <button className="small link" disabled={!result} onClick={() => move([0])}>
            <RefreshCw /> Refresh
          </button>
          <button
            className="small icon"
            aria-label="Previous names"
            disabled={!offset || !page}
            onClick={() => move(offsets.slice(0, -1))}
          >
            <ChevronLeft />
          </button>
          <button
            className="small icon"
            aria-label="Next names"
            disabled={next == null}
            onClick={() => next != null && move([...offsets, next])}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      {result instanceof Error && (
        <div className="between well">
          <p role="alert">Couldn’t load names. {result.message}</p>
          <button className="small" onClick={() => move([...offsets])}>
            Try again
          </button>
        </div>
      )}
      {!!page?.terms.length && (
        <ul>
          {page.terms.map(({ word, count, reason, example, chapter }) => (
            <li key={word} className="between">
              <div className="grow">
                <div className="row wrap">
                  <strong>{word}</strong>
                  <small>
                    {n(count)} {count === 1 ? "mention" : "mentions"} without a rule
                    {reason && " · " + reason}
                  </small>
                </div>
                <p className="serif">{example}</p>
                {titles.get(chapter) && <small>{titles.get(chapter)}</small>}
              </div>
              <button
                className="small"
                aria-label={"Add pronunciation for " + word}
                onClick={() => choose(word)}
              >
                <Plus /> Add
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function Words() {
  const book = useBook(),
    { revision, error, refresh, note, busy } = useApp()
  const [active, set] = useState<Partial<Word>>(),
    [finding, findNames] = useState(false),
    [q, filter] = useState("")
  const suggestions = useLoad(
    () => api<{ word: string; count: number }[]>("books/" + book.id + "/vocabulary"),
    [revision],
  )
  async function load(file: File) {
    const data = new FormData()
    data.set("file", file)
    const count = await api<number>("books/" + book.id + "/dictionary", data)
    await refresh()
    note(n(count) + " pronunciations imported for this book.")
  }
  return (
    <>
      <header>
        <div>
          <h1>Pronunciations</h1>
          <p>Change how a word sounds while keeping the script and captions intact.</p>
        </div>
        <div className="row">
          <button aria-expanded={finding} onClick={() => findNames(!finding)}>
            <BookSearch /> Find names
          </button>
          <button className="primary" onClick={() => set({})}>
            <Plus />
            Add word
          </button>
        </div>
      </header>
      {finding && <NameFinder choose={(word) => set({ word })} />}
      <div className="between view-header">
        <label className="search">
          <Search />
          <input type="search" placeholder="Find a word" value={q} onChange={(e) => filter(e.target.value)} />
        </label>
        <label className="btn">
          <FileUp />
          Import dictionary
          <input
            className="sr"
            type="file"
            disabled={busy}
            accept=".csv,.json,.txt,.tsv"
            onChange={(e) => {
              if (e.target.files?.length) load(e.target.files[0]).catch(error)
              e.target.value = ""
            }}
          />
        </label>
      </div>
      <div className="panel">
        {book.words.length ? (
          book.words
            .filter((w) => w.word.toLowerCase().includes(q.toLowerCase()))
            .map((w) => (
              <div key={w.id} className="cast-row word-row">
                <strong>{w.word}</strong>
                <div>
                  <span>{w.fallback}</span>
                  <p>{w.ipa && "/" + w.ipa + "/"}</p>
                </div>
                <small>{w.scope === "actor" ? w.actor : w.scope}</small>
                <button className="small" onClick={() => set(w)}>
                  <Pencil />
                  Edit
                </button>
              </div>
            ))
        ) : (
          <Empty>
            <BookOpen />
            <h3>Your dictionary is empty</h3>
            <p>Add a name or an invented word, then listen to the result.</p>
          </Empty>
        )}
      </div>
      <p className="hint">
        Import UTF-8 CSV or JSON with word, ipa and fallback fields, or tab-separated text in that order.
        Imports apply to this book.
      </p>
      {suggestions && suggestions.length > 0 && (
        <>
          <h3 className="subhead">Words to check</h3>
          <div className="row wrap">
            {suggestions.map((s) => (
              <button className="chip" key={s.word} onClick={() => set({ word: s.word })}>
                {s.word}
                <small>{s.count}</small>
              </button>
            ))}
          </div>
        </>
      )}
      {active && <WordForm entry={active} close={() => set(undefined)} />}
    </>
  )
}
export function WordForm({ entry, line, close }: { entry?: Partial<Word>; line?: Line; close: () => void }) {
  const book = useBook(),
    { busy } = useApp()
  const { saving, dismiss, save } = useDialogSave(close)
  const [w, set] = useState<Word>({
    word: "",
    scope: line ? "line" : "book",
    ipa: "",
    fallback: "",
    actor: line?.speaker || "Narrator",
    line: line?.id || "",
    ...entry,
  })
  const [voice, choose] = useState(
    book.actors.find((a) => a.name === (line?.speaker || "Narrator"))?.voice || "mesmer:edwin",
  )
  const [remove, ask] = useState(false)
  const update = (k: string, v: string) => set({ ...w, [k]: v })
  const valid = w.word.trim() && (w.fallback.trim() || w.ipa.trim())
  function write() {
    if (remove) return api("words/" + w.id, undefined, "DELETE")
    return api("books/" + book.id + "/words", w)
  }
  return (
    <SaveModal saving={saving} title={entry?.id ? "Edit pronunciation" : "Add pronunciation"} close={dismiss}>
      <form
        onSubmit={(e) => {
          e.preventDefault()
          void save(write)
        }}
      >
        {line && <p className="well">{line.text}</p>}
        <div className="two">
          <Field label="Original word">
            <input
              value={w.word}
              required
              disabled={!!w.id}
              onChange={(e) => update("word", e.target.value)}
            />
          </Field>
          <Field label="Applies to">
            <select value={w.scope} disabled={!!w.id} onChange={(e) => update("scope", e.target.value)}>
              {w.line && <option value="line">This line</option>}
              <option value="book">This book</option>
              <option value="actor">One character</option>
              {book.series && <option value="series">This series</option>}
              <option value="global">Every book</option>
            </select>
          </Field>
        </div>
        {w.scope === "actor" && (
          <Field label="Character">
            <select disabled={!!w.id} value={w.actor} onChange={(e) => update("actor", e.target.value)}>
              <option disabled value="">
                Choose character
              </option>
              {book.actors.map((a) => (
                <option key={a.id}>{a.name}</option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Spoken spelling" hint="Used by Qwen and connected voice models.">
          <input
            placeholder="GRAY-hay-vun"
            value={w.fallback}
            onChange={(e) => update("fallback", e.target.value)}
          />
        </Field>
        <Field label="IPA · optional" hint="Mesmer approximates IPA. Other engines use the spelling above.">
          <input placeholder="ˈɡreɪheɪvən" value={w.ipa} onChange={(e) => update("ipa", e.target.value)} />
        </Field>
        <div className="keyboard">
          {[..."ˈˌːəæɑɒɔɛɪʊʌɜðθŋʃʒɡɹ"].map((k) => (
            <button type="button" key={k} onClick={() => update("ipa", w.ipa + k)}>
              {k}
            </button>
          ))}
        </div>
        <div className="row">
          <VoiceSelect value={voice} onChange={choose} />
          <Preview
            voice={voice}
            text={w.word}
            label="Hear word"
            data={{ word: w.word, ipa: w.ipa, fallback: w.fallback }}
          />
        </div>
        {line && (
          <Preview
            voice={voice}
            label="Hear in context"
            text={line.text}
            data={{ word: w.word, ipa: w.ipa, fallback: w.fallback }}
          />
        )}
        <div className="actions">
          {w.id && (
            <button type="button" disabled={busy} className="ghost push danger" onClick={() => ask(!remove)}>
              <Trash2 />
              {remove ? "Keep word" : "Remove"}
            </button>
          )}
          <button type="button" onClick={dismiss}>
            Cancel
          </button>
          <button className="primary" disabled={!valid || busy || (w.scope === "actor" && !w.actor)}>
            <Check />
            {saving ? "Saving…" : remove ? "Confirm removal" : "Save word"}
          </button>
        </div>
      </form>
    </SaveModal>
  )
}
