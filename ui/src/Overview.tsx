import { useRef, useState } from "react"
import {
  ArrowRight,
  Check,
  ChevronRight,
  Clock3,
  Flag,
  Headphones,
  LoaderCircle,
  Mic2,
  Play,
  Settings2,
  UsersRound,
} from "lucide-react"
import {
  api,
  duration,
  estimatedDuration,
  engine,
  Modal,
  n,
  OpenFolder,
  Progress,
  qs,
  stats,
  suggestSpeechCheck,
  useApp,
  useBook,
  useChapterPlayer,
  useLoad,
  type Lines,
  type Stats,
} from "./core"
import { BookSettings, Cover } from "./Library"
import { BlindAudition } from "./Audition"
import "./overview-tools.css"

const formats = [
  ["m4b", "Audiobook with chapters (.m4b)"],
  ["mp3", "One MP3 file"],
  ["chapters", "An MP3 for each chapter"],
]

type Change = { voice: string } | { solo: boolean }

export function Overview() {
  const book = useBook()
  const { setup, run, navigate, refresh, busy, job, error, stop, revision } = useApp()
  const [dialog, show] = useState("")
  const [pending, setPending] = useState<Change>()
  const [saving, setSaving] = useState(false)
  const [format, setFormat] = useState("m4b")
  const chapterSearch = useRef<HTMLInputElement>(null)
  const [sampling, setSampling] = useState(false)
  const record = useChapterPlayer()
  const total = stats(book.chapters)
  const narrator = book.actors.find((a) => a.name === "Narrator")!
  const characters = book.actors.filter((a) => a.name !== "Narrator" && a.n)
  const voices = setup.voices.filter((v) => v.available)
  const local = !narrator.voice.startsWith("external:")
  const selected = voices.find((v) => v.id === narrator.voice)
  const groups = [...new Set(voices.map((v) => v.engine))]
  const chapter = book.chapters[0]
  const first = useLoad(
    () => api<Lines>("books/" + book.id + "/lines" + qs({ limit: 12 })),
    [book.id, revision],
  )
  const sample = first?.items.find((l) => l.kind === "narration" && l.text.length > 22)?.text
  const reading = sampling && busy && job?.name === "Record audio" && job.book === book.id
  const exporting = busy && job?.name === "Export" && job.book === book.id
  const disabled = busy || saving
  const latest = book.exports[0]
  const finished = total.ready === total.total
  const hasChapters = book.chapters.length > 1
  const autoCheck = setup.audit && book.language.toLowerCase() === "english" && suggestSpeechCheck(book)

  async function apply(change: Change) {
    setSaving(true)
    setPending(undefined)
    stop()
    try {
      const path = "books/" + book.id
      if ("solo" in change) await api(path + "/solo", change)
      else await api(path + "/cast" + qs({ actor: narrator.id }), { ...narrator, voice: change.voice })
      await refresh()
    } catch (e) {
      error(e)
    } finally {
      setSaving(false)
    }
  }
  function change(c: Change) {
    if ("voice" in c ? c.voice === narrator.voice : c.solo === book.solo) return
    if (total.ready) setPending(c)
    else apply(c)
  }
  function compare() {
    stop()
    show("audition")
  }
  function review() {
    sessionStorage.setItem("review." + book.id, "1")
    navigate("Script")
  }
  function make() {
    run({ kind: "export", book: book.id, formats: [format], check_speech: autoCheck })
  }
  return (
    <div className="bookHome">
      <div className="heroBook">
        <Cover book={book} />
        <div className="grow">
          <div className="eyebrow accent">Your audiobook</div>
          <h1>{book.title}</h1>
          {book.author && <p>{book.author}</p>}
          <div className="row bookFacts">
            {hasChapters ? (
              <button className="link" onClick={() => chapterSearch.current?.focus()}>
                {n(book.chapters.length)} chapters
              </button>
            ) : (
              <span>{n(book.chapters.length)} chapter</span>
            )}
            <span className="dot" />
            <Clock3 />
            {finished ? duration(total.seconds) : "About " + duration(estimatedDuration(total))}
            <span className="dot" />
            <button className="link" onClick={() => show("details")}>
              Book details
            </button>
          </div>
        </div>
      </div>
      <div className="panel studioControls">
        <div className="voiceRow">
          <div className="between">
            <h2>Who’s reading?</h2>
            <button className="link" disabled={disabled || voices.length < 2} onClick={compare}>
              <Headphones /> Compare voices
            </button>
          </div>
          <div className="quickChoices">
            <div className="narratorSelect">
              <label htmlFor="reader">Narrator</label>
              <select
                id="reader"
                disabled={disabled}
                value={narrator.voice}
                onChange={(e) => change({ voice: e.target.value })}
              >
                {!selected && <option value={narrator.voice}>Choose a narrator</option>}
                {groups.map((group) => (
                  <optgroup key={group} label={engine(group)}>
                    {voices
                      .filter((v) => v.engine === group)
                      .map((v) => (
                        <option value={v.id} key={v.id}>
                          {v.name} · {engine(group)}
                        </option>
                      ))}
                  </optgroup>
                ))}
              </select>
            </div>
            {!!characters.length && (
              <div className="styleSelect">
                <span>Dialogue</span>
                <div className="tabs" role="group" aria-label="Dialogue voices">
                  <button
                    disabled={disabled}
                    aria-pressed={book.solo}
                    className={book.solo ? "selected" : ""}
                    onClick={() => change({ solo: true })}
                  >
                    <Mic2 /> One voice
                  </button>
                  <button
                    disabled={disabled}
                    aria-pressed={!book.solo}
                    className={!book.solo ? "selected" : ""}
                    onClick={() => change({ solo: false })}
                  >
                    <UsersRound /> Full cast
                  </button>
                </div>
              </div>
            )}
          </div>
          <div className="between wrap">
            <div className="row wrap sampleActions">
              <button
                className="samplePlay"
                disabled={disabled || !selected}
                onClick={() => {
                  setSampling(true)
                  record(chapter, 6)
                    .catch(error)
                    .finally(() => setSampling(false))
                }}
              >
                {reading ? <LoaderCircle className="spin" /> : <Play fill="currentColor" />}
                {reading ? "Recording sample…" : "Play sample"}
              </button>
              <button className="link" disabled={disabled} onClick={() => show("scenes")}>
                Choose scene
              </button>
            </div>
            <button className="link" onClick={() => navigate("Voice cast")}>
              {!book.solo && characters.length
                ? "Edit " + n(characters.length) + (characters.length === 1 ? " character" : " characters")
                : "Voice settings"}{" "}
              <ChevronRight />
            </button>
          </div>
          {!local && <small>Folio will ask before sending any text to this provider.</small>}
        </div>
        <div className="saveRow">
          <div className="between">
            <h2>Save as</h2>
            <button className="link" onClick={() => navigate("Export")}>
              <Settings2 /> More options
            </button>
          </div>
          <div className="quickChoices">
            <select
              disabled={disabled}
              aria-label="Audiobook format"
              value={format}
              onChange={(e) => setFormat(e.target.value)}
            >
              {formats.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
            <button className="primary" onClick={make} disabled={disabled || !selected}>
              {exporting ? (
                <>
                  <LoaderCircle className="spin" /> Making audiobook…
                </>
              ) : (
                <>
                  Make audiobook <ArrowRight />
                </>
              )}
            </button>
          </div>
          <small>
            {autoCheck ? "Speech checks are on. " : ""}You can stop and resume without losing finished lines.
          </small>
        </div>
      </div>
      {latest && (
        <div className="between bookFile">
          <Check />
          <div className="grow">
            <strong>Latest export</strong>
            <p>{latest.name}</p>
          </div>
          <OpenFolder id={latest.id} />
        </div>
      )}
      {!!total.flagged && (
        <button className="bookReview" onClick={review}>
          <Flag /> Review {n(total.flagged)} flagged {total.flagged === 1 ? "line" : "lines"} <ChevronRight />
        </button>
      )}
      {book.warnings.length > 0 && (
        <button className="link" onClick={() => navigate("Script")}>
          Check import notes <ChevronRight />
        </button>
      )}
      {hasChapters && (
        <ChapterList key={book.id} searchRef={chapterSearch} total={total} disabled={disabled || !selected} />
      )}
      {dialog === "details" && <BookSettings close={() => show("")} />}
      {dialog === "scenes" && <ScenePicker key={book.id} close={() => show("")} />}
      {dialog === "audition" && (
        <BlindAudition
          initialText={sample}
          close={() => show("")}
          chooseLabel="Use as narrator"
          chooseNarrator={(voice) => {
            show("")
            change({ voice })
          }}
        />
      )}
      {pending && (
        <Modal title="Change the voices?" close={() => setPending(undefined)}>
          <p>
            Folio will record affected lines again next time you play or export. Locked takes and exported
            files stay as they are.
          </p>
          <div className="actions">
            <button onClick={() => setPending(undefined)}>Cancel</button>
            <button className="primary" onClick={() => apply(pending)}>
              Change voices
            </button>
          </div>
        </Modal>
      )}
    </div>
  )
}

type Scene = {
  first_line: string
  chapter: string
  number: number
  idx: number
  count: number
  speakers: string[]
  excerpt: string
  reason: string
}

function ScenePicker({ close }: { close: () => void }) {
  const book = useBook()
  const { run, busy } = useApp()
  const highlights = useLoad(
    () => api<{ scenes: Scene[] }>("books/" + book.id + "/highlights").catch(() => null),
    [book.id],
  )

  async function play(scene: Scene) {
    close()
    await run({ kind: "scene", book: book.id, line: scene.first_line, limit: scene.count })
  }

  return (
    <Modal title="Choose a scene" wide close={close}>
      {highlights === undefined ? (
        <p className="row" role="status">
          <LoaderCircle className="spin" /> Finding scenes…
        </p>
      ) : highlights === null ? (
        <p role="alert">Couldn’t load scenes. Close this window and try again.</p>
      ) : !highlights.scenes.length ? (
        <p role="status">No scenes to recommend yet. Try Play sample to hear the opening.</p>
      ) : (
        highlights.scenes.slice(0, 3).map((scene) => (
          <article className="sceneChoice" key={scene.first_line}>
            <div className="between wrap">
              <div>
                <strong>
                  {book.chapters.find((chapter) => chapter.id === scene.chapter)?.title ||
                    "Chapter " + n(scene.number)}
                </strong>
                <small>
                  {n(scene.count)} {scene.count === 1 ? "line" : "lines"}
                </small>
              </div>
              <button className="small" disabled={busy} onClick={() => play(scene)}>
                <Play fill="currentColor" /> Play scene
              </button>
            </div>
            <p>{scene.excerpt}</p>
            {!!scene.speakers.length && (
              <small className="row">
                <UsersRound /> {scene.speakers.join(", ")}
              </small>
            )}
            <small>{scene.reason}</small>
          </article>
        ))
      )}
    </Modal>
  )
}

const pageSize = 12

function ChapterList({
  searchRef,
  total,
  disabled,
}: {
  searchRef: React.RefObject<HTMLInputElement | null>
  total: Stats
  disabled: boolean
}) {
  const { id, chapters } = useBook()
  const { navigate, error } = useApp()
  const record = useChapterPlayer()
  const [query, setQuery] = useState("")
  const [filter, setFilter] = useState("all")
  const [limit, setLimit] = useState(pageSize)
  const term = query.trim().toLowerCase()
  const number = /^\d+$/.test(term) ? Number(term) : null
  const matches = chapters
    .map((chapter, index) => ({ chapter, index }))
    .filter(({ chapter, index }) => {
      if (filter === "missing" && chapter.ready === chapter.total) return false
      if (filter === "ready" && chapter.ready !== chapter.total) return false
      if (filter === "flagged" && !chapter.flagged) return false
      if (number !== null) return index + 1 === number
      return chapter.title.toLowerCase().includes(term)
    })
  const next = matches.find(({ chapter }) => chapter.ready < chapter.total)

  function open(index: number) {
    sessionStorage.setItem("chapter." + id, String(index))
    navigate("Script")
  }

  return (
    <section className="panel chapterList" aria-labelledby="chapters-heading">
      <div className="between wrap">
        <div>
          <h2 id="chapters-heading">Chapters</h2>
          <small>
            {n(total.ready)} of {n(total.total)} lines recorded
          </small>
        </div>
        {next && (
          <button disabled={disabled} onClick={() => record(next.chapter).catch(error)}>
            <Mic2 /> {next.chapter.ready ? "Resume" : "Record"} chapter {n(next.index + 1)}
          </button>
        )}
      </div>
      <Progress value={total.total ? total.ready / total.total : 0} />
      <div className="row wrap chapterFilters">
        <input
          ref={searchRef}
          type="search"
          aria-label="Search chapters"
          placeholder="Chapter title or number"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value)
            setLimit(pageSize)
          }}
        />
        <select
          aria-label="Filter chapters"
          value={filter}
          onChange={(event) => {
            setFilter(event.target.value)
            setLimit(pageSize)
          }}
        >
          <option value="all">All chapters</option>
          <option value="missing">Missing audio</option>
          <option value="ready">Audio ready</option>
          <option value="flagged">Flagged lines</option>
        </select>
      </div>
      <small role="status">
        {matches.length
          ? `Showing ${n(Math.min(limit, matches.length))} of ${n(matches.length)}`
          : "No matching chapters"}
      </small>
      {matches.slice(0, limit).map(({ chapter, index }) => (
        <button className="chapterEntry" key={chapter.id} onClick={() => open(index)}>
          <span className="sr">Open in Script, chapter</span>
          <span>{index + 1}</span>
          <span className="grow">{chapter.title}</span>
          <small>
            {!!chapter.flagged && (
              <span className="chapterFlags">
                <Flag /> {n(chapter.flagged)} flagged
              </span>
            )}
            {chapter.ready === chapter.total ? (
              <span className="success">
                <Check /> Ready
              </span>
            ) : (
              `${n(chapter.ready)} / ${n(chapter.total)} recorded`
            )}
          </small>
          <ChevronRight />
        </button>
      ))}
      {!matches.length && (
        <button
          className="link"
          onClick={() => {
            setQuery("")
            setFilter("all")
            setLimit(pageSize)
            searchRef.current?.focus()
          }}
        >
          Show all chapters
        </button>
      )}
      {matches.length > limit && (
        <button className="link" onClick={() => setLimit(limit + pageSize)}>
          Show more chapters
        </button>
      )}
    </section>
  )
}
