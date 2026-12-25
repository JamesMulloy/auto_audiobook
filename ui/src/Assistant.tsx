import { Fragment, useEffect, useState } from "react"
import { Check, Copy, LockKeyhole, BookOpen, Plug, ShieldCheck } from "lucide-react"
import { api, qs, useApp, Modal } from "./core"
import "./assistant.css"

type Access = {
  grants: { book: string; title: string; expires: number }[]
  command: string
  args: string[]
}

export function useAccess(revision: number, error: (reason: unknown) => void) {
  const [data, set] = useState<Access>()
  const [version, reload] = useState(0)
  useEffect(() => {
    let ignore = false
    api<Access>("chat-access")
      .then((result) => {
        if (!ignore) set(result)
      })
      .catch((reason) => {
        if (!ignore) error(reason)
      })
    return () => {
      ignore = true
    }
  }, [revision, version])
  useEffect(() => {
    if (!data?.grants.length) return
    const next = Math.min(...data.grants.map((g) => g.expires)) * 1000
    const timer = window.setTimeout(() => reload((n) => n + 1), Math.max(1000, next - Date.now() + 100))
    return () => clearTimeout(timer)
  }, [data])
  return { data, refresh: () => reload((n) => n + 1) }
}

function CopyButton({ text, label, primary = false }: { text: string; label: string; primary?: boolean }) {
  const [copied, set] = useState(false)
  const { note } = useApp()
  useEffect(() => {
    if (!copied) return
    const timer = window.setTimeout(() => set(false), 2000)
    return () => clearTimeout(timer)
  }, [copied])
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      set(true)
    } catch {
      note("Clipboard unavailable. Select the text and press Ctrl+C.", true)
    }
  }
  return (
    <button className={primary ? "primary" : "small"} onClick={copy} aria-live="polite">
      {copied ? (
        <>
          <Check />
          Copied
        </>
      ) : (
        <>
          <Copy />
          {label}
        </>
      )}
    </button>
  )
}

function ConnectionConfig({ data }: { data: Access }) {
  const [unattended, setUnattended] = useState(false)
  const args = unattended ? [...data.args, "--unattended"] : data.args
  const setup = JSON.stringify({ mcpServers: { folio: { command: data.command, args } } }, null, 2)
  const fields = [
    ["command", data.command],
    ...args.map((arg, i) => [args.length === 1 ? "argument" : `argument ${i + 1}`, arg]),
  ]
  return (
    <div className="stack">
      <p>
        In a trusted chat app, add a local MCP server named <strong>folio</strong>. Copy the JSON or enter the
        command and each argument separately. Restart the connection and ask it to list your Folio books.
      </p>
      <div className="assistant-mode">
        <label className="row">
          <input
            type="checkbox"
            checked={unattended}
            onChange={(e) => setUnattended(e.target.checked)}
            aria-describedby="unattended-details"
          />
          <strong>Use unattended mode in the copied configuration</strong>
        </label>
        <p id="unattended-details">
          In this mode, Folio starts without a window or approval prompts. The chat app can read all active
          books and notebooks, save notes, import local files, correct speakers and send text to speech
          providers that may charge you.
        </p>
      </div>
      <div className="assistant-config">
        {fields.map(([label, value]) => (
          <Fragment key={label}>
            <span className="eyebrow">{label}</span>
            <code>{value}</code>
          </Fragment>
        ))}
      </div>
      <div className="row wrap">
        {fields.map(([label, value]) => (
          <CopyButton key={label} label={`Copy ${label}`} text={value} />
        ))}
        <CopyButton key={setup} label="Copy JSON" text={setup} />
      </div>
      <small>
        {!unattended && "Folio can open automatically when your assistant calls a tool. "}
        No API key is needed for this connection.
      </small>
    </div>
  )
}

export function Assistant({ access }: { access: ReturnType<typeof useAccess> }) {
  const { book, error, note } = useApp()
  const { data, refresh } = access
  const [pending, wait] = useState("")
  const [connecting, connect] = useState(false)
  const tasks = [
    {
      label: "Make an audiobook",
      prompt:
        "Help me make an audiobook. Ask one question at a time, let me compare two local narrators, then use my choices to export a chaptered M4B.",
    },
    {
      label: "Cast characters",
      prompt:
        "Read my script and notebook. Let me compare voices on the main characters’ own dialogue, then play a short scene with our cast. Save our choices in the notebook.",
    },
    {
      label: "Check speakers",
      prompt:
        "Check flagged dialogue against the surrounding lines in my script. Correct clear speaker mistakes, summarize what changed and ask me about ambiguous lines.",
    },
    {
      label: "Pronounce names",
      prompt:
        "Find names in my script that may be tricky to pronounce. Take them one at a time and let me hear two pronunciations before I choose.",
    },
    {
      label: "Choose a scene",
      prompt:
        "Suggest two short scenes from my script featuring the main cast. Tell me who speaks in each and play the one I pick.",
    },
    {
      label: "Check before export",
      prompt:
        "Check my recordings without reading the script. Tell me what would block export, what still needs recording, and what to review. Wait for me before making changes or exporting.",
    },
  ]
  const [selected, choose] = useState(0)
  const target = book
    ? "Use Folio book " + book.id + "."
    : "Use Folio. Help me choose a book from my library or import one."
  const prompt = target + " " + tasks[selected].prompt
  async function revoke(id: string) {
    wait(id)
    try {
      await api("chat-access/revoke" + qs({ book: id }), {})
      refresh()
      note("Sharing stopped for this book on regular connections.")
    } catch (e) {
      error(e)
    } finally {
      wait("")
    }
  }
  return (
    <>
      <header>
        <div>
          <h1>Assistant</h1>
          <p>Talk to Folio from a chat app that supports the Model Context Protocol (MCP).</p>
        </div>
        <button onClick={() => connect(true)}>
          <Plug />
          Connect a chat app
        </button>
      </header>
      <div className="assistant-sections">
        <section className="panel assistant-start">
          <div className="assistant-target">
            <BookOpen />
            <span>{book?.title || "Your library"}</span>
          </div>
          <h2>Start a conversation</h2>
          <div className="assistant-starters" role="group" aria-label="Conversation starters">
            {tasks.map(({ label }, i) => (
              <button key={label} className="small" aria-pressed={selected === i} onClick={() => choose(i)}>
                {label}
              </button>
            ))}
          </div>
          <p className="assistant-prompt">{prompt}</p>
          <div className="row wrap">
            <CopyButton key={prompt} primary text={prompt} label="Copy prompt" />
            <small>Paste it into your connected chat.</small>
          </div>
        </section>
        <section className="panel assistant-access" aria-label="Book access">
          <h3>
            <ShieldCheck />
            Book access for regular connections
          </h3>
          {!data ? (
            <div className="row">
              <span>Checking access…</span>
              <button className="small" onClick={refresh}>
                Refresh
              </button>
            </div>
          ) : data.grants.length ? (
            data.grants.map(({ book: id, title, expires }) => (
              <div key={id} className="between shared-book">
                <div>
                  <strong>{title}</strong>
                  <p>
                    Script and notebook shared until{" "}
                    {new Date(expires * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
                  </p>
                </div>
                <button disabled={!!pending} onClick={() => revoke(id)}>
                  {pending === id ? "Stopping…" : "Stop sharing"}
                </button>
              </div>
            ))
          ) : (
            <strong className="row">
              <LockKeyhole />
              No scripts or notebooks shared
            </strong>
          )}
          <p>
            Assistants can see book details and casts, audition voices, and start exports. Sharing a script
            and notebook requires approval for each book and connection. Access lasts one hour or until you
            close Folio. A chat may keep text it already received.
          </p>
          <p>
            <strong>Stop sharing</strong> only affects regular connections. Unattended connections can read
            all active books and notebooks. To end that access, remove <code>--unattended</code> in your chat
            app and restart the connection.
          </p>
        </section>
        {connecting && (
          <Modal title="Connect a chat app" close={() => connect(false)} wide>
            {data ? <ConnectionConfig data={data} /> : <p>Loading configuration…</p>}
          </Modal>
        )}
      </div>
    </>
  )
}
