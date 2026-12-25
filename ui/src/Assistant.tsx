import { useEffect, useState } from "react"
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

export function Assistant({ access }: { access: ReturnType<typeof useAccess> }) {
  const { book, error, note } = useApp()
  const { data, refresh } = access
  const [pending, wait] = useState("")
  const [connecting, connect] = useState(false)
  const tasks = [
    {
      label: "Make an audiobook",
      prompt:
        "Help me make an audiobook. Ask one question at a time, let me compare two local narrators, then confirm the cast and export a chaptered M4B.",
    },
    {
      label: "Cast characters",
      prompt:
        "Ask to read my script and notebook. Let me compare voices on the main characters’ own dialogue, then play a short scene with our cast. Save our choices in the notebook.",
    },
    {
      label: "Check speakers",
      prompt:
        "Ask to read my script, then check flagged dialogue in context. Show me your proposed speaker corrections and let me review them in Folio.",
    },
    {
      label: "Pronounce names",
      prompt:
        "Ask to read my script, then find names that may be tricky to pronounce. Take them one at a time and let me hear two pronunciations before I choose.",
    },
    {
      label: "Choose a scene",
      prompt:
        "Ask to read my script, then suggest two short scenes featuring the main cast. Tell me who speaks in each and play the one I pick.",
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
      note("Sharing stopped for this book.")
    } catch (e) {
      error(e)
    } finally {
      wait("")
    }
  }
  const setup =
    data && JSON.stringify({ mcpServers: { folio: { command: data.command, args: data.args } } }, null, 2)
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
            Book access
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
            Connected assistants can see book details and casts, audition voices, and start exports. Reading
            the script or notebook requires your approval for each book and connection.
          </p>
          <p>
            Access lasts one hour or until you close Folio. Stopping access can’t remove text already sent to
            a chat.
          </p>
        </section>
        {connecting && (
          <Modal title="Connect a chat app" close={() => connect(false)} wide>
            <div className="stack">
              <p>
                In a trusted chat app, add a local MCP server named <strong>folio</strong>. Use the command
                and argument below, or copy the JSON configuration. Restart the connection and ask it to list
                your Folio books.
              </p>
              {data && setup && (
                <>
                  <div className="assistant-config">
                    <span className="eyebrow">Command</span>
                    <code>{data.command}</code>
                    <span className="eyebrow">Argument</span>
                    <code>{data.args[0]}</code>
                  </div>
                  <div className="row wrap">
                    <CopyButton label="Copy command" text={data.command} />
                    <CopyButton label="Copy argument" text={data.args[0]} />
                    <CopyButton label="Copy JSON" text={setup} />
                  </div>
                </>
              )}
              <small>
                Folio can open automatically when your assistant calls a tool. No API key is needed for this
                connection.
              </small>
            </div>
          </Modal>
        )}
      </div>
    </>
  )
}
