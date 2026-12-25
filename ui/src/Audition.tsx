import { useEffect, useRef, useState, type RefObject } from "react"
import { Check, ChevronRight, Headphones, LoaderCircle, Pause, Play, RotateCcw, Shuffle } from "lucide-react"
import { api, duration, engine, Field, media, Modal, useApp, VoiceSelect, type Voice } from "./core"

const passage =
  "The lighthouse at Greyhaven had been dark for twenty years. On the last evening of October, it blinked. Nell set down her cup and counted the flashes. Three short ones, then a long one. Somewhere in the house, a telephone began to ring."

type Take = { voice: Voice; audio: string; loudness?: number | null }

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
  const [together, playBoth] = useState(false)
  const firstPlayer = useRef<HTMLAudioElement>(null)
  const secondPlayer = useRef<HTMLAudioElement>(null)
  const closed = useRef(false)
  const current = useRef<HTMLAudioElement | null>(null)
  const duplicate = pair[0].id === pair[1].id
  const sameSpeaker =
    !duplicate &&
    pair.every((v) => /^(breeze|fish):/.test(v.id)) &&
    pair[0].id.replace(/^[^:]+:/, "") === pair[1].id.replace(/^[^:]+:/, "")
  const [a, b] = takes.map((take) => take.loudness)
  const target = a != null && b != null ? Math.min(a, b) : null

  async function remember() {
    await api("preferred-narrator", { voice: favorite })
    await refresh()
    dismiss()
    note("Saved for new books. Returning series keep their cast.")
  }

  function dismiss() {
    closed.current = true
    close()
  }

  function shuffle(clips: Take[]) {
    current.current?.pause()
    playBoth(false)
    newRound((r) => r + 1)
    reveal(false)
    pick("")
    setTakes(Math.random() < 0.5 ? clips : [...clips].reverse())
  }

  async function record() {
    const clips: Take[] = []
    try {
      // Ask for any provider approvals in selection order, then randomize only for listening.
      for (const voice of pair) {
        setRecording(clips.length + 1)
        const result = await run(
          { kind: "preview", voice: voice.id, text: text.trim(), book: book?.id, audition: true },
          { noPlay: true },
        )
        if (closed.current || !result?.audio) return
        clips.push({ voice, audio: result.audio, loudness: result.loudness })
      }
      shuffle(clips)
    } finally {
      setRecording(0)
    }
  }

  function listen(player: HTMLAudioElement, both = false) {
    playBoth(both)
    if (current.current !== player) current.current?.pause()
    current.current = player
    player.play().catch((reason) => {
      if (reason.name !== "AbortError") {
        playBoth(false)
        error(new Error("Couldn’t play this take. Try another pair."))
      }
    })
  }
  function pause() {
    playBoth(false)
    current.current?.pause()
  }
  function sequence() {
    if (together) return pause()
    firstPlayer.current!.currentTime = 0
    secondPlayer.current!.currentTime = 0
    listen(firstPlayer.current!, true)
  }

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
      close={dismiss}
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
                    listen={listen}
                    pause={pause}
                    onEnd={() => {
                      if (together && !i) listen(secondPlayer.current!, true)
                      else playBoth(false)
                    }}
                    volume={target != null && loudness != null ? 10 ** ((target - loudness) / 20) : 1}
                  />
                  <button
                    className="full"
                    aria-pressed={favorite === voice.id}
                    onClick={() => {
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
          {target != null && (
            <small className="audition-level">Playback volume matched for comparison.</small>
          )}
          <div className="actions">
            <button className="ghost push" onClick={() => setTakes([])}>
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
              <button onClick={() => shuffle(takes)}>
                <Shuffle />
                Shuffle again
              </button>
            )}
            {favorite && !book && !favorite.startsWith("external:") && (
              <button
                className="primary"
                onClick={() => remember().catch(error)}
                disabled={setup.preferred_narrator === favorite}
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
  listen,
  pause,
  playerRef: ref,
  onEnd,
}: {
  label: string
  audio: string
  volume: number
  listen: (a: HTMLAudioElement) => void
  pause: () => void
  playerRef: RefObject<HTMLAudioElement | null>
  onEnd: () => void
}) {
  const [playing, setPlaying] = useState(false)
  const [time, seek] = useState(0)
  const [length, setLength] = useState(0)
  useEffect(() => {
    const player = ref.current!
    player.volume = volume
    return () => player.pause()
  }, [ref, volume])
  return (
    <div>
      <audio
        ref={ref}
        preload="metadata"
        src={media(audio)}
        onLoadedMetadata={(e) => setLength(e.currentTarget.duration)}
        onTimeUpdate={(e) => seek(e.currentTarget.currentTime)}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={onEnd}
      />
      <div className="row">
        <button
          className="icon primary rounded"
          aria-label={(playing ? "Pause " : "Play ") + label}
          onClick={() => (playing ? pause() : listen(ref.current!))}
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
