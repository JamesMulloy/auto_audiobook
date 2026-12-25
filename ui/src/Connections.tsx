import { useState } from "react"
import {
  Check,
  Plus,
  Server,
  Globe,
  Terminal,
  KeyRound,
  LoaderCircle,
  Mic2,
  Pencil,
  Trash2,
  PlugZap,
  Brain,
  ChevronRight,
  Cable,
} from "lucide-react"
import { useApp, api, Modal, Field, type Connection, Empty, OpenFolder, localVoiceCount } from "./core"
import { OpenRouterFields, SpeechRate } from "./OpenRouter"

type Kind = Connection["kind"]
type Preset = {
  name: string
  adapter: string
  url?: string
  model?: string
  voices?: string
  hint: string
  group: string
  kind?: Kind
}
const presets: Preset[] = [
  {
    name: "Ollama",
    adapter: "ollama",
    url: "http://127.0.0.1:11434",
    group: "Local server",
    hint: "Pick a downloaded model or use the first local model.",
    kind: "analysis",
  },
  {
    name: "LM Studio",
    adapter: "openai",
    url: "http://127.0.0.1:1234/v1",
    group: "Local server",
    hint: "Start the local server, then find models.",
    kind: "analysis",
  },
  {
    name: "Local OpenAI-compatible",
    adapter: "openai",
    url: "http://127.0.0.1:8000/v1",
    group: "Local server",
    hint: "For local servers with OpenAI-style routes.",
  },
  {
    name: "ChatGPT · Codex CLI",
    adapter: "codex",
    group: "Signed-in tools",
    hint: "Uses your installed Codex CLI. Sign in with ChatGPT using codex login. Plan limits apply.",
    kind: "analysis",
  },
  {
    name: "Claude Code",
    adapter: "claude",
    group: "Signed-in tools",
    hint: "Uses your installed Claude Code CLI. Run claude auth login with a supported account. Plan limits apply.",
    kind: "analysis",
  },
  {
    name: "OpenAI",
    adapter: "openai",
    url: "https://api.openai.com/v1",
    group: "API key",
    hint: "OpenAI API billing is separate from ChatGPT.",
    voices: "alloy, ash, ballad, coral, echo, fable, nova, onyx, sage, shimmer, verse",
  },
  {
    name: "Anthropic",
    adapter: "anthropic",
    url: "https://api.anthropic.com/v1",
    group: "API key",
    hint: "Choose a Claude model available to your API account.",
    kind: "analysis",
  },
  {
    name: "Gemini",
    adapter: "gemini",
    url: "https://generativelanguage.googleapis.com/v1beta",
    group: "API key",
    hint: "Use your Google AI Studio API key.",
    voices: "Kore, Puck, Charon, Aoede, Fenrir, Leda, Orus, Zephyr",
  },
  {
    name: "ElevenLabs",
    adapter: "eleven",
    url: "https://api.elevenlabs.io/v1",
    group: "API key",
    hint: "Use voice IDs from your ElevenLabs library.",
    kind: "speech",
    model: "eleven_multilingual_v2",
  },
  {
    name: "OpenRouter",
    adapter: "openai",
    url: "https://openrouter.ai/api/v1",
    group: "API key",
    hint: "Use the full provider/model ID.",
    kind: "analysis",
  },
  {
    name: "OpenRouter",
    adapter: "openrouter",
    url: "https://openrouter.ai/api/v1",
    group: "API key",
    hint: "Choose a model and voices. Prices are in US dollars.",
    kind: "speech",
  },
  {
    name: "OpenAI-compatible API",
    adapter: "openai",
    group: "Custom",
    hint: "Supply the base URL, including /v1 if needed.",
  },
  {
    name: "Custom HTTP",
    adapter: "http",
    group: "Custom",
    hint: "Send a custom JSON body to an HTTP endpoint.",
  },
  {
    name: "Local command",
    adapter: "command",
    group: "Custom",
    hint: "Use a local model or a provider’s supported CLI via a trusted adapter.",
  },
]
function make(p: Preset, kind: Kind): Connection {
  const speech = kind === "speech"
  return {
    name: p.name,
    kind,
    adapter: p.adapter,
    id: "",
    endpoint: p.url || "",
    model: p.model || (p.name === "OpenAI" ? (speech ? "gpt-4o-mini-tts" : "gpt-4.1-mini") : ""),
    voices: speech ? p.voices || "" : "",
    auth: "Authorization",
    prefix: "Bearer ",
    args: "[]",
    rawPcm: 0,
    body:
      p.adapter === "http"
        ? JSON.stringify(
            speech
              ? { model: "{{model}}", voice: "{{voice}}", text: "{{text}}" }
              : { model: "{{model}}", prompt: "{{prompt}}" },
            null,
            2,
          )
        : "",
    path: "",
  }
}
export function Connections() {
  const { setup, busy, run } = useApp()
  const [kind, choose] = useState<Kind>(),
    [editing, edit] = useState<Connection>(),
    [hint, show] = useState("")
  return (
    <>
      <header>
        <div>
          <h1>Connections</h1>
          <p>Mix and match models for speaker detection and speech.</p>
        </div>
        <button className="primary" onClick={() => choose("analysis")}>
          <Plus />
          Add connection
        </button>
      </header>
      {(["analysis", "speech"] as Kind[]).map((k) => (
        <section key={k}>
          <div className="between subhead">
            <h3 className="row">
              {k === "speech" ? (
                <>
                  <Mic2 />
                  Voice models
                </>
              ) : (
                <>
                  <Brain />
                  Language models
                </>
              )}
            </h3>
            <button className="link" onClick={() => choose(k)}>
              <Plus />
              Add model
            </button>
          </div>
          <div className="panel">
            <div className="connection">
              <div className="tile">
                <Server />
              </div>
              <div className="grow">
                <strong>{k === "analysis" ? "Built-in script parser" : "On-device voices"}</strong>
                <p>
                  {k === "analysis"
                    ? "Automatic first pass on import · No account required"
                    : localVoiceCount(setup.voices) + " installed · Manage in Voice library"}
                </p>
              </div>
              <span className="pill">Local</span>
            </div>
            {setup.connections
              .filter((p) => p.kind === k)
              .map((p) => (
                <div className="connection" key={p.id}>
                  <div className="tile">
                    {p.adapter === "command" || !p.endpoint ? (
                      <Terminal />
                    ) : p.hasKey ? (
                      <KeyRound />
                    ) : (
                      <Globe />
                    )}
                  </div>
                  <div className="grow">
                    <strong>{p.name}</strong>
                    <p>
                      {p.model || (p.adapter === "ollama" ? "First downloaded model" : "Default model")} ·{" "}
                      {p.endpoint || "CLI sign-in"}
                    </p>
                    <SpeechRate connection={p} />
                  </div>
                  <button
                    disabled={busy}
                    className="small"
                    onClick={() => run({ kind: "test", provider: p.id })}
                  >
                    <PlugZap />
                    Test
                  </button>
                  <button
                    className="ghost icon"
                    title={"Edit " + p.name}
                    aria-label={"Edit " + p.name}
                    onClick={() => {
                      edit(p)
                      show("")
                    }}
                  >
                    <Pencil />
                  </button>
                </div>
              ))}
          </div>
        </section>
      ))}
      <div className="footer-tip">
        <p>
          Connections only run when you choose them. Secrets are encrypted for this Windows user. Connected
          services receive text when you approve a request.
        </p>
        <OpenFolder label="Library folder" />
      </div>
      {kind && !editing && (
        <Modal
          title="Add a connection"
          subtitle="Choose the task, then pick your provider."
          close={() => choose(undefined)}
          wide
        >
          <div className="tabs">
            <button className={kind === "analysis" ? "selected" : ""} onClick={() => choose("analysis")}>
              <Brain />
              Analyze text
            </button>
            <button className={kind === "speech" ? "selected" : ""} onClick={() => choose("speech")}>
              <Mic2 />
              Generate speech
            </button>
          </div>
          {["Local server", "Signed-in tools", "API key", "Custom"].map((g) => {
            const list = presets.filter((p) => (p.kind === kind || !p.kind) && p.group === g)
            return list.length ? (
              <div key={g}>
                <div className="eyebrow">{g}</div>
                <div className="providers">
                  {list.map((p) => (
                    <button
                      key={p.name}
                      onClick={() => {
                        edit(make(p, kind))
                        show(p.hint)
                      }}
                    >
                      {p.name}
                      <ChevronRight />
                    </button>
                  ))}
                </div>
              </div>
            ) : null
          })}
          {kind === "speech" && (
            <p>
              For a signed-in speech tool, choose Local command and use its supported CLI. A chat subscription
              doesn’t automatically include API speech.
            </p>
          )}
        </Modal>
      )}
      {editing && (
        <Form
          original={editing}
          hint={hint}
          close={() => {
            edit(undefined)
            choose(undefined)
          }}
        />
      )}
    </>
  )
}

function Form({ original, hint, close }: { original: Connection; hint: string; close: () => void }) {
  const { refresh, error, busy, note } = useApp()
  const [p, set] = useState(original),
    [remove, ask] = useState(false),
    [models, list] = useState<string[]>(),
    [loading, load] = useState(false)
  const update = (k: keyof Connection, v: unknown) => set((p) => ({ ...p, [k]: v }))
  const speech = p.kind === "speech",
    cli = ["codex", "claude"].includes(p.adapter),
    cmd = p.adapter === "command",
    custom = p.adapter === "http",
    router = p.adapter === "openrouter"
  const preset =
    presets.find((x) => x.name === p.name && x.adapter === p.adapter) ||
    presets.find((x) => x.adapter === p.adapter)
  async function save() {
    if (remove) await api("connections/" + p.id, undefined, "DELETE")
    else await api("connections", p)
    await refresh()
    close()
    note(remove ? "Connection removed." : "Connection saved. Use Test to check it.")
  }
  async function discover() {
    load(true)
    try {
      const items = await api<string[]>("discover", p)
      list(items)
      if (p.adapter === "eleven") update("voices", items.join(", "))
      else if (!p.model && items.length) {
        const speechId = items.find((x) => /tts|speech|voice|kokoro/i.test(x))
        update(
          "model",
          speech ? speechId || "" : items.find((x) => !/tts|speech|audio|embed|whisper|image/i.test(x)) || "",
        )
      }
    } catch (e) {
      error(e)
    } finally {
      load(false)
    }
  }
  const nameField = (
    <Field label="Connection name">
      <input value={p.name} required onChange={(e) => update("name", e.target.value)} />
    </Field>
  )
  const keyField = !cli && !p.copyKeyFrom && (
    <Field
      label={"API key" + (p.hasKey ? " · saved" : "")}
      hint={
        p.hasKey
          ? "Leave blank to keep the saved key."
          : router
            ? "Required even for free models."
            : "Optional for local servers. Stored with Windows encryption."
      }
    >
      <input
        type="password"
        required={router && !p.hasKey && !remove}
        autoComplete="off"
        value={p.key || ""}
        disabled={p.clear}
        onChange={(e) => update("key", e.target.value)}
        placeholder={p.hasKey ? "••••••••" : router ? "OpenRouter API key" : "Optional"}
      />
    </Field>
  )
  return (
    <Modal
      title={original.id ? "Edit connection" : "Connect " + original.name}
      subtitle={hint || preset?.hint}
      close={close}
      wide
    >
      <form
        onSubmit={(e) => {
          e.preventDefault()
          save().catch(error)
        }}
      >
        {router ? (
          <>
            <OpenRouterFields p={p} set={set} />
            <div className="two">
              {nameField}
              {keyField}
            </div>
          </>
        ) : (
          nameField
        )}
        {!cli && !router && (
          <Field
            label={cmd ? "Program path" : custom ? "Full endpoint" : "Base URL"}
            hint={
              cmd
                ? "Only use programs you trust. This program runs as you, without a shell."
                : p.adapter === "openai"
                  ? speech
                    ? "Folio appends /audio/speech."
                    : "Folio appends /chat/completions."
                  : undefined
            }
          >
            <input
              required
              type={cmd ? "text" : "url"}
              value={p.endpoint}
              onChange={(e) => update("endpoint", e.target.value)}
              placeholder={cmd ? "C:\\Tools\\voice.exe" : "https://…"}
            />
          </Field>
        )}
        {cmd && (
          <>
            <Field label="Arguments · JSON array">
              <input value={p.args} onChange={(e) => update("args", e.target.value)} />
            </Field>
            <label className="check">
              <input
                type="checkbox"
                checked={!!p.plain}
                onChange={(e) => update("plain", e.target.checked)}
              />
              Send plain text to the program
            </label>
            <p className="well">
              {p.plain
                ? "Folio sends only the text. Set the model and voice in Arguments."
                : "Folio sends one UTF-8 JSON object on standard input with " +
                  (speech
                    ? "model, voice, text, instructions and language."
                    : "model, prompt and text.")}{" "}
              Return {speech ? "audio bytes" : "the answer text"} on standard output. A saved key is available
              as AUDIOBOOK_API_KEY.
            </p>
          </>
        )}
        {!router && keyField}
        {p.hasKey && (
          <label className="check">
            <input type="checkbox" checked={!!p.clear} onChange={(e) => update("clear", e.target.checked)} />
            Remove saved key
          </label>
        )}
        {!router && (
          <div className="row end">
            <Field label="Model ID">
              <input
                list="modelOptions"
                required={!cli && !cmd && !custom && p.adapter !== "ollama"}
                placeholder={
                  cli
                    ? "Use CLI default"
                    : p.adapter === "ollama"
                      ? "First downloaded model"
                      : "Enter model ID"
                }
                value={p.model}
                onChange={(e) => update("model", e.target.value)}
              />
            </Field>
            {!cli && !cmd && !custom && (
              <button type="button" disabled={loading || !p.endpoint} onClick={discover}>
                {loading ? <LoaderCircle className="spin" /> : <Cable />}
                {p.adapter === "eleven" ? "Find voices" : "Find models"}
              </button>
            )}
          </div>
        )}
        {models &&
          p.adapter !== "eleven" &&
          (models.length ? (
            <select
              aria-label="Discovered models"
              value={p.model}
              onChange={(e) => update("model", e.target.value)}
            >
              <option value="">Choose from {models.length} models</option>
              {models.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
          ) : (
            <Empty>No models found</Empty>
          ))}
        {speech && !router && (
          <Field label="Voice IDs" hint="Comma-separated. Each appears in Voice library and Voice cast.">
            <textarea value={p.voices} rows={2} required onChange={(e) => update("voices", e.target.value)} />
          </Field>
        )}
        {custom && (
          <>
            <div className="two">
              <Field label="Key header">
                <input value={p.auth} onChange={(e) => update("auth", e.target.value)} />
              </Field>
              <Field label="Key prefix (include trailing space)">
                <input value={p.prefix} onChange={(e) => update("prefix", e.target.value)} />
              </Field>
            </div>
            <Field
              label="JSON request body"
              hint={
                speech
                  ? "Use {{model}}, {{text}}, {{voice}}, {{instructions}}, {{language}}."
                  : "Use {{prompt}} and {{model}}. Do not paste secrets into the body."
              }
            >
              <textarea
                required
                className="code"
                rows={6}
                value={p.body}
                onChange={(e) => update("body", e.target.value)}
              />
            </Field>
            <Field
              label={speech ? "Base64 audio field" : "Response text field"}
              hint="Use a dotted path such as data.0.audio. Leave empty for a raw response."
            >
              <input value={p.path} onChange={(e) => update("path", e.target.value)} />
            </Field>
          </>
        )}
        {(cmd || custom) && speech && (
          <Field
            label="Raw PCM rate"
            hint="Set to 0 for WAV, FLAC or MP3. Otherwise enter the mono 16-bit PCM sample rate."
          >
            <input type="number" value={p.rawPcm} onChange={(e) => update("rawPcm", +e.target.value)} />
          </Field>
        )}
        {remove && <p className="warning banner">This removes the connection and saved key.</p>}
        <div className="actions">
          {p.id && (
            <button type="button" className="ghost danger push" onClick={() => ask(!remove)}>
              <Trash2 />
              {remove ? "Keep" : "Remove"}
            </button>
          )}
          <button type="button" onClick={close}>
            Cancel
          </button>
          <button
            className="primary"
            formNoValidate={remove}
            disabled={busy || loading || (router && !remove && !p.model.trim())}
          >
            <Check />
            {remove ? "Confirm removal" : "Save connection"}
          </button>
        </div>
      </form>
    </Modal>
  )
}
