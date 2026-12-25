import { test as base, expect, type Page } from "@playwright/test"
import { spawn } from "node:child_process"
import { once } from "node:events"
import { mkdtemp, rm } from "node:fs/promises"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { createInterface } from "node:readline"

export type Folio = { home: string; url: string; open(page: Page): Promise<void> }

export const test = base.extend<{ folio: Folio }>({
  folio: async ({}, use) => {
    const home = await mkdtemp(join(tmpdir(), "folio-e2e-"))
    try {
      const server = spawn("../.venv/Scripts/python.exe", ["../folio.py", "--test-server"], {
        env: { ...process.env, AUTOBOOK_HOME: home, PYTHONDONTWRITEBYTECODE: "1" },
        stdio: ["ignore", "pipe", "inherit"],
        windowsHide: true,
      })
      const closed = once(server, "close")
      try {
        const lines = createInterface({ input: server.stdout })
        const [url] = await Promise.race([
          once(lines, "line", { signal: AbortSignal.timeout(15000) }),
          closed.then(([code]) => {
            throw new Error(`Folio exited before announcing its URL (code ${code})`)
          }),
        ])
        if (!/^http:\/\/127\.0\.0\.1:\d+\/#\S+$/.test(url)) throw new Error("Invalid Folio test URL")
        await use({
          home,
          url,
          async open(page) {
            // The URL is printed just before Uvicorn starts listening.
            await expect(async () => {
              await page.goto(url)
            }).toPass({ timeout: 5000 })
          },
        })
      } finally {
        if (server.pid && server.exitCode === null && server.signalCode === null) server.kill()
        await closed
      }
    } finally {
      await rm(home, { recursive: true, force: true, maxRetries: 3 })
    }
  },
})
