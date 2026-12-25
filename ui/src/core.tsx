import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react"
import { X, Play, Check, FolderOpen, LoaderCircle } from "lucide-react"
import type { SpeechUsage } from "./OpenRouter"

const token = location.hash.slice(1) || sessionStorage.getItem("folio") || ""
if (location.hash) {
  sessionStorage.setItem("folio", token)
  history.replaceState(null, "", location.pathname)
}
export const media = (name: string) => "/media/" + encodeURIComponent(name) + "?k=" + token
export const qs = (obj: Record<string, string | number | boolean>) =>
  "?" + new URLSearchParams(Object.entries(obj).map(([k, v]) => [k, String(v)])).toString()

export async function api<T = unknown>(
  path: string,
  data?: unknown,
  method = data === undefined ? "GET" : "POST",
): Promise<T> {
  const form = data instanceof FormData
  const r = await fetch("/api/" + path, {
    method,
    headers: {
      "x-studio-key": token,
      ...(!form && data !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: form ? data : JSON.stringify(data),
  })
  if (!r.ok) {
    const e = await r.json().catch(() => ({}))
    throw new Error(e.detail || "The app could not finish this request.")
  }
  return r.json()
}
export const duration = (t: number) => {
  let n = Math.round(t || 0),
    h = Math.floor(n / 3600),
    m = Math.floor((n % 3600) / 60),
    s = n % 60
  return (h ? h + ":" + String(m).padStart(2, "0") : m) + ":" + String(s).padStart(2, "0")
}
export const n = (value: number) => value.toLocaleString("en-US")
export type Page =
  | "Library"
  | "Overview"
  | "Script"
  | "Voice cast"
  | "Pronunciations"
  | "Notebook"
  | "Export"
  | "Voices"
  | "Connections"
  | "Assistant"
export type SpeechPrice = {
  perCharacter: number
  basis: "free" | "character" | "byte" | "second" | "token"
  note: string
}
export type SpeechSettings = {
  model: string
  format: string
  instructions: boolean
  maxCharacters?: number | null
  price?: SpeechPrice | null
  checked?: string | null
}
export type Connection = {
  id: string
  name: string
  kind: "analysis" | "speech"
  adapter: string
  model: string
  endpoint: string
  key?: string
  hasKey?: boolean
  clear?: boolean
  voices: string
  body: string
  path: string
  auth: string
  prefix: string
  args: string
  rawPcm: number
  speech?: SpeechSettings | null
  copyKeyFrom?: string
  plain?: boolean
}
export type Voice = {
  id: string
  name: string
  engine: string
  detail: string
  available: boolean
  audio?: string
}
export const localVoiceCount = (voices: Voice[]) =>
  voices.filter((v) => v.available && !v.id.startsWith("external:")).length

export type Setup = {
  preferred_narrator?: string
  voices: Voice[]
  connections: Connection[]
  folder: string
  design: boolean
  design_engines?: string[]
  clone: boolean
  reference_engines?: string[]
  audit: boolean
  output: string
  desktop: boolean
}
export type Word = {
  id?: string
  word: string
  ipa: string
  fallback: string
  scope: string
  actor: string
  line: string
}
export type Actor = {
  id: string
  name: string
  aliases: string
  voice: string
  direction: string
  rate: number
  n: number
}
export type Stats = {
  total: number
  ready: number
  flagged: number
  chars: number
  seconds: number
  pending_chars: number
}
export type Chapter = Stats & { id: string; idx: number; title: string }
export const estimatedDuration = (stats: Stats) => stats.seconds + stats.pending_chars / 14
export type Summary = {
  id: string
  title: string
  author: string
  cover: string
  series: string
  profile: string
  language: string
  archived: number
  updated: number
}
export type ShelfBook = Summary & Stats & { chapters: number }
export type Book = Summary & {
  solo: boolean
  actors: Actor[]
  chapters: Chapter[]
  warnings: string[]
  words: Word[]
  exports: { name: string; id: string; files: string; path: string; time: number }[]
}
export type Line = {
  id: string
  chapter: string
  number: number
  title: string
  idx: number
  original: string
  text: string
  kind: string
  speaker: string
  emotion: string
  delivery: string
  review: string
  issue: string
  confidence: number
  speed: number
  pause: number
  before: number
  locked: number
  seconds: number
  audio: string
  take: number
}
export type Lines = { total: number; items: Line[] }
export type Approval = {
  ids: string[]
  message: string
  changes?: { line: string; before: string; after: string; number: number; idx: number; text: string }[]
  byProvider?: Record<string, SpeechUsage>
}
export type Job = {
  id: string
  state: string
  book: string
  name: string
  message: string
  total: number
  done: number
  audio?: string
  loudness?: number | null
  voice?: string
  export?: string
  seconds: number
  started: number
  review?: boolean
  assistant?: boolean
  assistantRevision?: number
  clips?: { voice: string; audio: string; spoken_as?: string }[]
  scene?: { audio: string; seconds: number }
  approval?: Approval
}
export type Request = {
  kind: string
  book?: string
  actor?: string
  voice?: string
  chapter?: string
  line?: string
  limit?: number
  formats?: string[]
  provider?: string
  [key: string]: unknown
}
export type PlayItem = {
  chapter?: string
  audio: string
  text: string
  speaker?: string
  pause?: number
  before?: number
  id?: string
  idx?: number
  kind?: string
}
export type Note = { message: string; error?: boolean; folder?: string }
export type Model = {
  page: Page
  book: Book | null
  setup: Setup
  busy: boolean
  job: Job | null
  revision: number
  playing?: string
  following?: PlayItem
  navigate: (page: Page) => void
  open: (id: string) => Promise<void>
  refresh: () => Promise<void>
  run: (data: Request, options?: { then?: (job: Job) => void; noPlay?: boolean }) => Promise<Job | null>
  upload: (body: FormData) => Promise<void>
  note: (message: string, error?: boolean) => void
  error: (reason: unknown) => void
  play: (clips: PlayItem[], title?: string) => void
  beginPlayback: () => () => boolean
  stop: () => void
}
export const Context = createContext<Model>(null!)
export const useApp = () => useContext(Context)
export function useBook() {
  return useApp().book!
}

export function suggestSpeechCheck(book: Book) {
  return book.actors.some(
    (a) => (book.solo ? a.name === "Narrator" : a.n > 0) && /^(qwen|breeze|fish|library):/.test(a.voice),
  )
}

export function useChapterPlayer() {
  const { run, play, beginPlayback } = useApp()
  const book = useBook()
  return async (chapter: Chapter, limit = 0) => {
    const current = beginPlayback()
    if (chapter.ready !== chapter.total) {
      const job = await run({ kind: "record", book: book.id, chapter: chapter.id, limit }, { noPlay: true })
      if (!job || !current()) return
    }
    const clips: Line[] = []
    do {
      const page = await api<Lines>(
        "books/" +
          book.id +
          "/lines" +
          qs({ chapter: chapter.id, limit: limit || 250, offset: clips.length }),
      )
      if (!current()) return
      clips.push(...page.items)
      if (limit || clips.length >= page.total || page.items.length === 0) break
    } while (true)
    play(clips, chapter.title)
  }
}

export function stats(chapters: Chapter[]): Stats {
  return chapters.reduce(
    (t, c) => ({
      total: t.total + c.total,
      ready: t.ready + c.ready,
      flagged: t.flagged + c.flagged,
      seconds: t.seconds + c.seconds,
      chars: t.chars + c.chars,
      pending_chars: t.pending_chars + c.pending_chars,
    }),
    { total: 0, ready: 0, flagged: 0, seconds: 0, chars: 0, pending_chars: 0 },
  )
}
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, set] = useState<T>()
  const { error } = useApp()
  useEffect(() => {
    let ignore = false
    load()
      .then((d) => {
        if (!ignore) set(d)
      })
      .catch(error)
    return () => {
      ignore = true
    }
  }, deps)
  return data
}
export function Modal({
  title,
  children,
  close,
  wide = false,
  subtitle,
}: {
  title: string
  children: ReactNode
  close: () => void
  wide?: boolean
  subtitle?: string
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    let el = ref.current!
    el.showModal()
    return () => el.close()
  }, [])
  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      className={wide ? "wide" : ""}
      aria-label={title}
    >
      <div className="modal-title">
        <div>
          <h2>{title}</h2>
          {subtitle && <p>{subtitle}</p>}
        </div>
        <button className="icon ghost" type="button" aria-label="Close dialog" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  )
}
export function OpenFolder({ id, label = "Open folder" }: { id?: string; label?: string }) {
  const { error } = useApp()
  return (
    <button
      type="button"
      className="small"
      onClick={() => api("open" + qs({ export: id || "" }), {}).catch(error)}
    >
      <FolderOpen />
      {label}
    </button>
  )
}
export function Progress({ value }: { value: number }) {
  return (
    <div className="track">
      <span style={{ width: Math.max(0, Math.min(1, value)) * 100 + "%" }} />
    </div>
  )
}
export function Avatar({ name }: { name: string }) {
  const i = Array.from(name).reduce((sum, c) => sum + c.charCodeAt(0), 0)
  return (
    <span
      aria-hidden
      className={"avatar tone" + (name === "Narrator" ? 0 : name === "Unknown" ? 6 : 1 + (i % 5))}
    >
      {name === "Unknown" ? "?" : name.slice(0, 1).toUpperCase()}
    </span>
  )
}
export function VoiceSelect({
  value,
  onChange,
  label = "Voice",
  availableOnly = false,
}: {
  value: string
  onChange: (v: string) => void
  label?: string
  availableOnly?: boolean
}) {
  const { setup } = useApp()
  const voices = availableOnly ? setup.voices.filter((v) => v.available) : setup.voices
  const groups = [...new Set(voices.map((v) => v.engine))]
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      {!voices.some((v) => v.id === value) && <option value={value}>Choose another voice</option>}
      {groups.map((g) => (
        <optgroup key={g} label={engine(g)}>
          {voices
            .filter((v) => v.engine === g)
            .map((v) => (
              <option value={v.id} key={v.id} disabled={!v.available}>
                {v.name}
                {v.available ? (v.detail ? " · " + v.detail : "") : " · Not installed"}
              </option>
            ))}
        </optgroup>
      ))}
    </select>
  )
}
export const engine = (g: string) =>
  (
    ({
      mesmer: "Mesmer",
      qwen: "Qwen3-TTS",
      breeze: "Breeze TTS 2",
      fish: "Fish Audio S2 Pro",
      library: "My voices",
    }) as Record<string, string>
  )[g] || g
export function Preview({
  voice,
  text = "The rain had stopped, and the streets were bright with morning light.",
  actor = "",
  label = "",
  data = {},
}: {
  voice: string
  text?: string
  actor?: string
  label?: string
  data?: Partial<Request>
}) {
  const { run, busy, book, setup } = useApp()
  const [pending, wait] = useState(false)
  async function preview() {
    wait(true)
    try {
      await run({ kind: "preview", voice, text, book: book?.id, actor, ...data })
    } finally {
      wait(false)
    }
  }
  return (
    <button
      type="button"
      className={label ? "" : "icon rounded"}
      title="Preview voice"
      aria-label={label || "Preview voice"}
      disabled={busy || !setup.voices.find((v) => v.id === voice)?.available || !text}
      onClick={preview}
    >
      {pending ? <LoaderCircle className="spin" /> : <Play size={16} fill="currentColor" />}
      {label}
    </button>
  )
}
export function Saved() {
  return (
    <span className="muted row">
      <Check size={15} />
      Saved locally
    </span>
  )
}
export function Loading() {
  return (
    <div className="loading">
      <LoaderCircle className="spin" />
      Opening…
    </div>
  )
}
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>
}
