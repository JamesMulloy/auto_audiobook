import { useEffect, useState, type Dispatch, type SetStateAction } from "react"
import { ArrowDownWideNarrow, LoaderCircle, RefreshCw, X } from "lucide-react"
import { api, Field, useApp, type Connection, type SpeechPrice, type SpeechSettings } from "./core"

type SpeechModel = {
  id: string
  name: string
  voices: { id: string; name: string }[]
  settings: SpeechSettings
}
type Catalog = { models: SpeechModel[]; warning: string }
export type SpeechUsage = { chars: number; bytes: number }

const dollars = (value: number) => value.toLocaleString("en-US", { style: "currency", currency: "USD" })

function rate(price: SpeechPrice | null | undefined, short = false) {
  if (!price) return "Price unavailable"
  if (price.basis === "free") return short ? "Free" : "Free · $0 per character"
  const estimate = price.basis !== "character"
  const million = dollars(price.perCharacter * 1_000_000)
  if (short) return (estimate ? "≈ " : "") + million + " / 1M"
  const unit = price.perCharacter.toLocaleString("en-US", { maximumSignificantDigits: 5 })
  return (estimate ? "Estimated " : "") + "$" + unit + " per character · " + million + " per million"
}

export function SpeechRate({ connection, usage }: { connection: Connection; usage?: SpeechUsage }) {
  if (connection.adapter !== "openrouter") return null
  const { price, checked } = connection.speech || {}
  const cost = price && usage && (price.basis === "byte" ? usage.bytes : usage.chars) * price.perCharacter
  return (
    <p className="speech-rate">
      {usage && cost ? (
        <strong>
          {cost < 0.01 ? "Under $0.01" : "About " + dollars(cost)} for {usage.chars.toLocaleString()}{" "}
          characters
          <br />
        </strong>
      ) : null}
      {rate(price)}
      {checked && " · Checked " + checked}
    </p>
  )
}

function selectModel(p: Connection, model: SpeechModel, previous?: SpeechModel) {
  const autoName = !p.name || p.name === "OpenRouter" || p.name === "OpenRouter · " + previous?.name
  return {
    ...p,
    name: autoName ? "OpenRouter · " + model.name : p.name,
    model: model.id,
    speech: model.settings,
    voices: model.voices[0]?.id || "",
  }
}

export function OpenRouterFields({ p, set }: { p: Connection; set: Dispatch<SetStateAction<Connection>> }) {
  const { setup } = useApp()
  const [catalog, show] = useState<Catalog>()
  const [revision, refresh] = useState(0)
  const [loading, load] = useState(true)
  const [manual, enter] = useState(false)
  const [custom, editIds] = useState(false)
  const [byPrice, sortByPrice] = useState(false)
  const savedKeys = setup.connections.filter((x) => x.adapter === "openrouter" && x.hasKey)
  useEffect(() => {
    let active = true
    load(true)
    api<Catalog>("openrouter/speech-models")
      .then((result) => {
        if (!active) return
        show(result)
        set((current) => {
          if (!current.model && revision === 0 && result.models.length)
            return selectModel(current, result.models[0])
          const found = result.models.find((m) => m.id === current.model)
          if (!found || (result.warning && current.speech)) return current
          return { ...current, speech: found.settings }
        })
      })
      .catch(() => {
        if (active) show({ models: [], warning: "Couldn’t load models. Refresh or enter an ID manually." })
      })
      .finally(() => {
        if (active) load(false)
      })
    return () => {
      active = false
    }
  }, [revision, set])
  const models = catalog?.models || []
  const sorted = byPrice
    ? [...models].sort(
        (a, b) => (a.settings.price?.perCharacter ?? Infinity) - (b.settings.price?.perCharacter ?? Infinity),
      )
    : models
  const current = models.find((m) => m.id === p.model)
  const choices = current?.voices || []
  const selected = [
    ...new Set(
      p.voices
        .split(/[,\n]/)
        .map((v) => v.trim())
        .filter(Boolean),
    ),
  ]
  const useIds = (ids: string[]) => set({ ...p, voices: ids.join(", ") })
  const isManual = manual || (!current && !loading)
  return (
    <>
      <div className="row end">
        <Field label="Speech model">
          <select
            aria-label="Speech model"
            disabled={loading}
            value={isManual ? "" : p.model}
            onChange={(e) => {
              const next = models.find((m) => m.id === e.target.value)
              enter(!next)
              editIds(false)
              if (next) set(selectModel(p, next, current))
              else
                set({
                  ...p,
                  model: "",
                  speech: null,
                  voices: "",
                  name: current && p.name === "OpenRouter · " + current.name ? "OpenRouter" : p.name,
                })
            }}
          >
            {loading && !catalog && <option value={p.model}>Loading OpenRouter models…</option>}
            {sorted.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name} · {rate(m.settings.price, true)}
              </option>
            ))}
            <option value="">Enter a model ID…</option>
          </select>
        </Field>
        <button
          type="button"
          aria-pressed={byPrice}
          aria-label="Lowest price first"
          className={byPrice ? "primary" : ""}
          title="Lowest price first"
          onClick={() => sortByPrice(!byPrice)}
        >
          <ArrowDownWideNarrow /> Price
        </button>
        <button type="button" disabled={loading} onClick={() => refresh(revision + 1)}>
          {loading ? <LoaderCircle className="spin" /> : <RefreshCw />} Refresh
        </button>
      </div>
      {catalog?.warning && (
        <p role="status" className="warning">
          {catalog.warning}
        </p>
      )}
      {isManual && (
        <Field label="Model ID" hint="Use the exact provider/model ID, including any :free suffix.">
          <input
            required
            value={p.model}
            onChange={(e) => {
              const model = e.target.value
              const found = models.find((m) => m.id === model)
              set({ ...p, model, speech: found?.settings })
            }}
          />
        </Field>
      )}
      {p.model && (
        <div className="well router-price">
          <strong>{rate(p.speech?.price)}</strong>
          {p.speech?.price?.note && <small>{p.speech.price.note}</small>}
          <small>
            {p.model}
            {p.speech?.checked && " · Checked " + p.speech.checked}
          </small>
        </div>
      )}
      {(!loading || catalog) && (
        <div className="router-voices">
          <div className="between">
            <strong>Voices</strong>
            {choices.length > 0 && (
              <button type="button" className="link" onClick={() => editIds(!custom)}>
                {custom ? "Choose from list" : "Edit voice IDs"}
              </button>
            )}
          </div>
          {custom || !choices.length ? (
            <Field
              label="Voice IDs"
              hint="Separate IDs with commas. Use @provider-default to omit the voice."
            >
              <textarea
                required
                rows={2}
                value={p.voices}
                onChange={(e) => set({ ...p, voices: e.target.value })}
              />
            </Field>
          ) : (
            <>
              <div className="router-chips">
                {selected.map((id) => {
                  const name = choices.find((v) => v.id === id)?.name || id
                  return (
                    <button
                      type="button"
                      className="small"
                      title={id}
                      key={id}
                      aria-label={"Remove " + name}
                      onClick={() => useIds(selected.filter((v) => v !== id))}
                    >
                      {name} <X />
                    </button>
                  )
                })}
              </div>
              {choices.some((v) => !selected.includes(v.id)) && (
                <select
                  aria-label="Add voice"
                  required={!selected.length}
                  value=""
                  onChange={(e) => useIds([...selected, e.target.value])}
                >
                  <option value="" disabled>
                    {selected.length ? "Add another voice…" : "Choose a voice…"}
                  </option>
                  {choices
                    .filter((v) => !selected.includes(v.id))
                    .map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name}
                      </option>
                    ))}
                </select>
              )}
            </>
          )}
        </div>
      )}
      {!p.id && savedKeys.length > 0 && (
        <Field label="OpenRouter key">
          <select
            value={p.copyKeyFrom || ""}
            onChange={(e) => set({ ...p, key: "", copyKeyFrom: e.target.value })}
          >
            <option value="">Enter a new key</option>
            {savedKeys.map((c) => (
              <option key={c.id} value={c.id}>
                Copy saved key from {c.name}
              </option>
            ))}
          </select>
        </Field>
      )}
    </>
  )
}
