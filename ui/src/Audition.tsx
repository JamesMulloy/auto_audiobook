import { useEffect, useEffectEvent, useId, useLayoutEffect, useRef, useState, type RefObject } from "react"
import { Check, ChevronRight, Headphones, LoaderCircle, Pause, Play, RotateCcw, Shuffle } from "lucide-react"
import { api, duration, engine, Field, media, Modal, useApp, VoiceSelect, type Voice } from "./core"
import "./audition-tools.css"

const passage =
  "The lighthouse at Greyhaven had been dark for twenty years. On the last evening of October, it blinked. Nell set down her cup and counted the flashes. Three short ones, then a long one. Somewhere in the house, a telephone began to ring."

type Take = { voice: Voice; audio: string; loudness?: number | null }
type Playback = { player: HTMLAudioElement; label: string; both: boolean }

export function BlindAudition({
  initialText,
  close,
  chooseNarrator,
  chooseLabel = "Try as narrator",
}: {
  initialText?: string
  close: () => void
  chooseNarrator?: (id: string) => void
  chooseLabel?: string
}) {
  const { setup, book, busy, run, error, refresh, note } = useApp()
  const voices = setup.voices.filter((v) => v.available)
  const [pair, setPair] = useState(() => {
    const first = voices.find((v) => v.id.startsWith("breeze:")) ?? voices[0]
    const rest = voices.filter((v) => v.id !== first.id)
    return [first, rest.find((v) => v.id.startsWith("fish:")) ?? rest[0]]
  })
  const [text, setText] = useState((initialText?.trim() || passage).slice(0, 300))
  const [recording, setRecording] = useState(0)
  const [takes, setTakes] = useState<Take[]>([])
  const [round, newRound] = useState(0)
  const [revealed, reveal] = useState(false)
  const [favorite, pick] = useState("")
  const [saving, setSaving] = useState(false)
  const [rate, setRate] = useState(1)
  const speedHint = useId()
  const [playing, setPlaying] = useState<Playback | null>(null)
  const together = playing?.both
  const firstPlayer = useRef<HTMLAudioElement>(null)
  const secondPlayer = useRef<HTMLAudioElement>(null)
  const closed = useRef(false)
  const active = useRef<Playback | null>(null)
  const preparing = useRef(false)
  const recordings = useRef(new Map<string, Take>())
  const duplicate = pair[0].id === pair[1].id
  const sameSpeaker =
    !duplicate &&
    pair.every((v) => /^(breeze|fish):/.test(v.id)) &&
    pair[0].id.replace(/^[^:]+:/, "") === pair[1].id.replace(/^[^:]+:/, "")
  const [a, b] = takes.map((take) => take.loudness)
  const target = a != null && b != null ? Math.min(a, b) : null

  useLayoutEffect(() => {
    closed.current = false
    return () => {
      closed.current = true
      active.current?.player.pause()
      active.current = null
    }
  }, [])

  async function remember() {
    if (saving) return
    setSaving(true)
    try {
      await api("preferred-narrator", { voice: favorite })
      await refresh()
      if (closed.current) return
      dismiss()
      note("Saved for new books. Returning series keep their cast.")
    } finally {
      if (!closed.current) setSaving(false)
    }
  }

  function dismiss() {
    closed.current = true
    pause()
    close()
  }

  function shuffle(clips: Take[]) {
    pause()
    newRound((r) => r + 1)
    reveal(false)
    pick("")
    setTakes(Math.random() < 0.5 ? clips : [...clips].reverse())
  }

  async function record() {
    if (preparing.current || busy || duplicate || !text.trim()) return
    preparing.current = true
    const clips: Take[] = []
    try {
      // Ask for any provider approvals in selection order, then randomize only for listening.
      for (const voice of pair) {
        // Keep completed takes if a later approval is declined or the pair is edited.
        const key = JSON.stringify([book?.id, voice.id, text.trim()])
        const cached = recordings.current.get(key)
        if (cached) {
          clips.push(cached)
          continue
        }
        setRecording(clips.length + 1)
        const result = await run(
          { kind: "preview", voice: voice.id, text: text.trim(), book: book?.id, audition: true },
          { noPlay: true },
        )
        if (closed.current || !result?.audio) return
        const take = { voice, audio: result.audio, loudness: result.loudness }
        recordings.current.set(key, take)
        clips.push(take)
      }
      shuffle(clips)
    } finally {
      preparing.current = false
      if (!closed.current) setRecording(0)
    }
  }

  function listen(player: HTMLAudioElement, both = false) {
    if (active.current?.player !== player) active.current?.player.pause()
    // A late rejection can belong to an earlier attempt on the same element.
    const request = { player, label: player === firstPlayer.current ? "A" : "B", both }
    active.current = request
    setPlaying(request)
    player.play().catch((reason) => {
      if (active.current !== request) return
      if (reason?.name === "AbortError") pause()
      else playbackFailed(player)
    })
  }
  function playbackFailed(player: HTMLAudioElement) {
    if (active.current?.player !== player) return
    pause()
    error(new Error("Couldn’t play this take. Try another pair."))
  }
  function pause() {
    active.current?.player.pause()
    active.current = null
    setPlaying(null)
  }
  function toggle(player: HTMLAudioElement) {
    if (active.current?.player === player) pause()
    else listen(player)
  }
  function ended(player: HTMLAudioElement) {
    if (active.current?.player !== player || !player.ended) return
    if (active.current.both && player === firstPlayer.current && secondPlayer.current) {
      listen(secondPlayer.current, true)
    } else pause()
  }
  function sequence() {
    if (together) return pause()
    firstPlayer.current!.currentTime = 0
    secondPlayer.current!.currentTime = 0
    listen(firstPlayer.current!, true)
  }

  const toggleFromKey = useEffectEvent(toggle)
  useEffect(() => {
    const dialog = firstPlayer.current?.closest("dialog")
    if (!dialog) return
    function shortcut(event: KeyboardEvent) {
      if (
        event.defaultPrevented ||
        event.repeat ||
        event.isComposing ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        !(event.target instanceof HTMLElement) ||
        event.target.isContentEditable ||
        event.target.closest("textarea, select, input:not([type=range])")
      )
        return
      const key = event.key.toLowerCase()
      const player = key === "a" ? firstPlayer.current : key === "b" ? secondPlayer.current : null
      if (!player) return
      event.preventDefault()
      toggleFromKey(player)
    }
    dialog.addEventListener("keydown", shortcut)
    return () => dialog.removeEventListener("keydown", shortcut)
  }, [takes])

  return (
    <Modal
      wide
      title="Blind audition"
      subtitle={
        !takes.length
          ? sameSpeaker
            ? `Two models will read as ${pair[0].name}. Their names stay hidden while you listen.`
            : "Choose two voices. You’ll hear the same passage in a random order."
          : revealed
            ? "Shuffle the same recordings to listen again without the names."
            : "Listen to both readings, then pick a favorite or reveal the voices."
      }
      close={() => {
        if (!saving) dismiss()
      }}
    >
      {!takes.length ? (
        <>
          <fieldset disabled={!!recording} className="stack">
            <div className="two">
              {pair.map((voice, i) => (
                <Field key={i} label={"Voice " + (i + 1)} hint={engine(voice.engine)}>
                  <VoiceSelect
                    label={"Voice " + (i + 1)}
                    availableOnly
                    value={voice.id}
                    onChange={(id) => {
                      const next = voices.find((v) => v.id === id)
                      if (next) setPair(pair.map((v, j) => (i === j ? next : v)))
                    }}
                  />
                </Field>
              ))}
            </div>
            <Field label="Passage" hint={text.length + " / 300 characters"}>
              <textarea
                className="serif"
                maxLength={300}
                rows={5}
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            </Field>
          </fieldset>
          {duplicate && <p className="banner warning">Choose two different voices.</p>}
          <div className="actions">
            <button onClick={dismiss}>{recording ? "Close audition" : "Cancel"}</button>
            <button
              className="primary"
              disabled={busy || !!recording || !text.trim() || duplicate}
              onClick={() => record().catch(error)}
            >
              {recording ? <LoaderCircle className="spin" /> : <Headphones />}
              {recording ? "Preparing " + recording + " of 2…" : "Prepare audition"}
            </button>
          </div>
        </>
      ) : (
        <>
          <div className="well text">{text.trim()}</div>
          <div className="two">
            {takes.map(({ voice, audio, loudness }, i) => {
              const letter = i ? "B" : "A"
              return (
                <div
                  key={letter}
                  className={"audition-take panel" + (favorite === voice.id ? " favorite" : "")}
                >
                  <h3>Voice {letter}</h3>
                  {revealed && (
                    <p>
                      {voice.name} · {engine(voice.engine)}
                    </p>
                  )}
                  <Player
                    key={round}
                    playerRef={i ? secondPlayer : firstPlayer}
                    label={letter}
                    audio={audio}
                    rate={rate}
                    playing={playing?.label === letter}
                    toggle={toggle}
                    listen={listen}
                    onPause={(player) => {
                      if (active.current?.player === player && player.paused && !player.ended) pause()
                    }}
                    onEnd={ended}
                    onError={playbackFailed}
                    volume={target != null && loudness != null ? 10 ** ((target - loudness) / 20) : 1}
                  />
                  <button
                    className="full"
                    disabled={saving}
                    aria-pressed={favorite === voice.id}
                    onClick={() => {
                      pause()
                      pick(voice.id)
                      reveal(true)
                    }}
                  >
                    {favorite === voice.id ? (
                      <>
                        <Check />
                        Favorite
                      </>
                    ) : (
                      "Pick " + letter
                    )}
                  </button>
                </div>
              )
            })}
          </div>
          <div className="audition-tools">
            <label>
              Playback speed
              <select
                className="compact"
                aria-describedby={speedHint}
                value={rate}
                onChange={(e) => setRate(Number(e.target.value))}
              >
                {[0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2].map((speed) => (
                  <option key={speed} value={speed}>
                    {speed}×
                  </option>
                ))}
              </select>
            </label>
            <small>
              <span id={speedHint}>Applies to both readings in this audition only.</span>
              <br />
              Press <kbd>A</kbd> or <kbd>B</kbd> to play or pause.
            </small>
            <span role="status">{playing ? "Playing " + playing.label : "Playback stopped"}</span>
          </div>
          {target != null && (
            <small className="audition-level">Playback volume matched for comparison.</small>
          )}
          <div className="actions">
            <button
              className="ghost push"
              disabled={saving}
              onClick={() => {
                pause()
                setTakes([])
              }}
            >
              Edit audition
            </button>
            {!favorite && (
              <button className={revealed ? "" : "primary"} onClick={sequence}>
                {together ? (
                  <>
                    <Pause /> Stop playback
                  </>
                ) : (
                  <>
                    <Play /> Play A then B
                  </>
                )}
              </button>
            )}
            {!revealed ? (
              <button onClick={() => reveal(true)}>Reveal voices</button>
            ) : (
              <button disabled={saving} onClick={() => shuffle(takes)}>
                <Shuffle />
                Shuffle again
              </button>
            )}
            {favorite && !book && !favorite.startsWith("external:") && (
              <button
                className="primary"
                onClick={() => remember().catch(error)}
                disabled={saving || setup.preferred_narrator === favorite}
              >
                {setup.preferred_narrator === favorite ? "Saved for new books" : "Use for new books"}
              </button>
            )}
            {favorite && chooseNarrator && (
              <button className="primary" onClick={() => chooseNarrator(favorite)}>
                {chooseLabel} <ChevronRight />
              </button>
            )}
          </div>
        </>
      )}
    </Modal>
  )
}

function Player({
  label,
  audio,
  volume,
  rate,
  playing,
  toggle,
  listen,
  onPause,
  onError,
  playerRef: ref,
  onEnd,
}: {
  label: string
  audio: string
  volume: number
  rate: number
  playing: boolean
  toggle: (a: HTMLAudioElement) => void
  listen: (a: HTMLAudioElement) => void
  onPause: (a: HTMLAudioElement) => void
  onError: (a: HTMLAudioElement) => void
  playerRef: RefObject<HTMLAudioElement | null>
  onEnd: (a: HTMLAudioElement) => void
}) {
  const [time, seek] = useState(0)
  const [length, setLength] = useState(0)
  useLayoutEffect(() => {
    const player = ref.current!
    player.volume = volume
    player.defaultPlaybackRate = rate
    player.playbackRate = rate
  }, [ref, volume, rate])
  return (
    <div>
      <audio
        ref={ref}
        preload="metadata"
        src={media(audio)}
        onLoadedMetadata={(e) => setLength(e.currentTarget.duration)}
        onTimeUpdate={(e) => seek(e.currentTarget.currentTime)}
        onPause={(e) => onPause(e.currentTarget)}
        onError={(e) => onError(e.currentTarget)}
        onEnded={(e) => onEnd(e.currentTarget)}
      />
      <div className="row">
        <button
          className="icon primary rounded"
          autoFocus={label === "A"}
          aria-keyshortcuts={label}
          aria-label={(playing ? "Pause " : "Play ") + label}
          onClick={() => toggle(ref.current!)}
        >
          {playing ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
        </button>
        <span className="time grow">
          {duration(time)} / {duration(length)}
        </span>
        <button
          className="icon ghost"
          aria-label={"Replay " + label}
          title="Play from start"
          onClick={() => {
            ref.current!.currentTime = 0
            listen(ref.current!)
          }}
        >
          <RotateCcw />
        </button>
      </div>
      <input
        aria-label={"Position " + label}
        aria-valuetext={duration(time) + " of " + duration(length)}
        type="range"
        min="0"
        max={length || 1}
        value={time}
        step=".01"
        onChange={(e) => (ref.current!.currentTime = Number(e.target.value))}
      />
    </div>
  )
}
