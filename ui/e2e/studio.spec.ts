import { expect, type APIRequestContext } from "@playwright/test"
import { execFileSync } from "node:child_process"
import { join } from "node:path"
import { readFile, stat, writeFile } from "node:fs/promises"
import { test, type Folio } from "./folio"

function connect(request: APIRequestContext, { home, url }: Folio) {
  const [, key] = JSON.parse(
    execFileSync(
      ".venv/Scripts/python.exe",
      ["-c", "from studio.bridge import SESSION, providers; print(providers.reveal(SESSION.read_text()))"],
      { cwd: "..", env: { ...process.env, AUTOBOOK_HOME: home }, encoding: "utf8" },
    ),
  )
  return async function chat(command: string, data = {}) {
    const response = await request.post(new URL("/api/assistant/" + command, url).href, {
      headers: { "x-assistant-key": key, "x-folio-client": "1".repeat(32) },
      data,
    })
    await expect(response).toBeOK()
    return response.json()
  }
}

test("a shared book supports casting notes, reviewed corrections and immediate revocation", async ({
  page,
  folio,
  request,
  context,
}, info) => {
  await page.setViewportSize({ width: 900, height: 640 })
  await folio.open(page)
  const chat = connect(request, folio)
  const button = (name: string) => page.getByRole("button", { name, exact: true })
  const dialog = page.getByRole("dialog")
  await button("Try the sample").click()
  await expect(button("Notebook")).toBeVisible()
  await expect(button("Assistant")).toBeInViewport({ ratio: 1 })
  await button("Assistant").click()
  await expect(page.getByText("No scripts or notebooks shared")).toBeVisible()
  await page.getByText("Connect a chat app").click()
  await context.grantPermissions(["clipboard-read", "clipboard-write"])
  const unattended = dialog.getByRole("checkbox", { name: /unattended mode/ })
  await expect(unattended).not.toBeChecked()
  await button("Copy JSON").click()
  const config = JSON.parse(await page.evaluate(() => navigator.clipboard.readText()))
  const { command, args } = config.mcpServers.folio
  expect(args).toEqual([expect.stringMatching(/folio_mcp\.py$/)])
  await unattended.check()
  await button("Copy argument 2").click()
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe("--unattended")
  await button("Copy JSON").click()
  const trusted = JSON.parse(await page.evaluate(() => navigator.clipboard.readText()))
  expect(trusted.mcpServers.folio).toEqual({ command, args: [...args, "--unattended"] })
  await button("Close dialog").click()
  await button("Connect a chat app").click()
  await expect(unattended).not.toBeChecked()
  await button("Close dialog").click()
  await button("Cast characters").click()
  await button("Copy prompt").click()
  const {
    books: [{ id: book }],
  } = await chat("list_books")
  expect(await page.evaluate(() => navigator.clipboard.readText())).toContain(book)
  const access = await chat("request_book_access", { book })
  await expect(dialog).toContainText("one hour")
  await dialog.getByRole("button", { name: "Continue" }).click()
  await expect(dialog).toBeHidden()
  expect((await chat("job_status", { job_id: access.job_id })).state).toBe("done")
  await expect(button("Stop sharing")).toBeVisible()
  await page.setViewportSize({ width: 1320, height: 840 })
  await page.locator("main").evaluate((container) => container.scrollTo(0, 0))
  await button("Dismiss").click()
  await expect(button("Copy prompt")).toBeVisible()
  await page.screenshot({ path: info.outputPath("assistant.png") })
  await button("Notebook").click()
  const brief = await chat("casting_brief", { book })
  const tomas = brief.roles.find((r: { name: string }) => r.name === "Tomas")
  await chat("save_note", {
    book,
    actor: tomas.actor_id,
    title: "The signal",
    body: "Count the flashes slowly.",
  })
  await expect(page.getByText("Count the flashes slowly.")).toBeVisible()
  await button("Add note").click()
  await dialog.getByLabel("Title").fill("Pacing")
  await dialog.getByLabel("Note", { exact: true }).fill("Pause between scenes.")
  await dialog.getByRole("button", { name: "Save note" }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByText("Pause between scenes.")).toBeVisible()
  expect((await chat("list_notes", { book })).total).toBe(2)
  await button("Dismiss").click()
  await page.screenshot({ path: info.outputPath("notebook.png") })
  const [line] = (await chat("read_passage", { book, speaker: "Tomas", limit: 1 })).lines
  const edit = await chat("assign_speakers", {
    book,
    changes: [{ line: line.id, expected_speaker: "Tomas", speaker: "Nell" }],
  })
  await expect(dialog).toContainText("Tomas → Nell")
  await expect(dialog).toContainText(line.text)
  await dialog.getByRole("button", { name: "Continue" }).click()
  await expect(dialog).toBeHidden()
  expect((await chat("job_status", { job_id: edit.job_id })).done).toBe(1)
  const first = (await chat("read_passage", { book, limit: 1 })).lines[0]
  await chat("preview_scene", { book, first_line: first.id, count: 4 })
  await expect(button("Play scene")).toBeVisible({ timeout: 20000 })
  await button("Play scene").click()
  await expect(page.locator(".player")).toContainText("Scene preview")
  await page.getByLabel("Player speed").selectOption("1.25")
  await expect(page.getByLabel("Player speed")).toHaveValue("1.25")
  await button("Dismiss scene").click()
  await expect(page.locator(".player")).toHaveCount(0)
  await page.locator("aside").getByText("Assistant", { exact: true }).click()
  await button("Stop sharing").click()
  await expect(page.getByText("No scripts or notebooks shared")).toBeVisible()
  expect((await chat("describe_book", { book })).text_access).toBe(false)
  await button("Notebook").click()
  await button("Delete Pacing").click()
  await dialog.getByRole("button", { name: "Delete note" }).click()
  await expect(page.getByText("Pause between scenes.")).toHaveCount(0)
})

test("chat auditions two spellings without changing the book or requiring script access", async ({
  page,
  folio,
  request,
}) => {
  await page.setViewportSize({ width: 900, height: 640 })
  await folio.open(page)
  const chat = connect(request, folio)
  await page.getByRole("button", { name: "Try the sample" }).click()
  await expect(page.getByRole("button", { name: "Overview" })).toBeVisible()
  const book = (await chat("list_books")).books[0].id
  const before = await chat("describe_book", { book })
  expect(before.text_access).toBe(false)
  await chat("preview_pronunciations", {
    book,
    word: "Greyhaven",
    spellings: ["Gray hay ven", "Gree hav en"],
    text: "All aboard for Greyhaven.",
  })
  const bar = page.getByRole("region", { name: "Voice samples from chat" })
  await expect(bar).toContainText("Pronunciation samples", { timeout: 20000 })
  await bar.getByRole("button", { name: "A · Gray hay ven" }).click()
  await expect(page.locator(".player")).toContainText("Gray hay ven")
  await bar.getByRole("button", { name: "B · Gree hav en" }).click()
  await expect(page.locator(".player")).toContainText("Gree hav en")
  await bar.getByRole("button", { name: "Dismiss voice samples" }).click()
  await expect(bar).toBeHidden()
  expect(await chat("describe_book", { book })).toEqual(before)
})

test("chat imports require desktop approval and the open book follows casting and export", async ({
  page,
  folio,
  request,
}, info) => {
  await folio.open(page)
  await expect(page.getByRole("button", { name: "Try the sample" })).toBeVisible()
  const chat = connect(request, folio)
  const file_path = join(folio.home, "The Lantern.txt")
  const text = "The lantern glowed in the window.\n\n“Come inside,” said Mira."
  await writeFile(file_path, text)
  const dialog = page.getByRole("dialog", { name: "Allow this assistant request?" })
  const first = await chat("import_book", { file_path })
  expect(first.needs_approval).toBe(true)
  await expect(dialog).toContainText(file_path)
  await expect(dialog).not.toContainText("API charges")
  await page.keyboard.press("Escape")
  await expect(dialog).toBeHidden()
  expect((await chat("job_status", { job_id: first.job_id })).state).toBe("stopped")
  expect((await chat("list_books")).total).toBe(0)

  const retry = await chat("import_book", { file_path })
  await dialog.getByRole("button", { name: "Continue" }).click()
  await expect(page.getByRole("heading", { name: "The Lantern" })).toBeVisible()
  expect(await readFile(file_path, "utf8")).toBe(text)
  const { book } = await chat("job_status", { job_id: retry.job_id })
  await chat("preview_voices", { book, voices: ["mesmer:maeve", "mesmer:edwin"] })
  const samples = page.getByRole("region", { name: "Voice samples from chat" })
  await expect(samples).toBeVisible({ timeout: 20000 })
  await page.screenshot({ path: info.outputPath("voice-samples.png") })
  await expect(page.getByLabel("Close player")).toHaveCount(0)
  await samples.getByRole("button", { name: "B · Edwin" }).click()
  await expect(page.locator(".player")).toContainText("B · Edwin")
  await samples.getByRole("button", { name: "A · Maeve" }).click()
  await expect(page.locator(".player")).toContainText("A · Maeve")
  await samples.getByLabel("Dismiss voice samples").click()
  await expect(samples).toBeHidden()
  await expect(page.locator(".player")).toHaveCount(0)
  await chat("set_cast", { book, solo: true, parts: [{ speaker: "Narrator", voice: "mesmer:maeve" }] })
  await expect(page.getByLabel("Narrator", { exact: true })).toHaveValue("mesmer:maeve")
  await expect(page.getByRole("button", { name: "One voice" })).toHaveAttribute("aria-pressed", "true")
  const { job_id } = await chat("make_audiobook", { book })
  await expect(page.locator(".bookFile")).toBeVisible({ timeout: 30000 })
  await expect(page.locator(".toast")).toContainText("Open folder")
  const { output } = await chat("job_status", { job_id })
  expect(output.files[0]).toMatch(/\.m4b$/)
  expect((await stat(output.files[0])).size).toBeGreaterThan(1000)
})

test("a local audiobook from the sample", async ({ page, folio }, info) => {
  const errors: string[] = []
  page.on("pageerror", (e) => {
    errors.push(String(e))
    console.error(e)
  })
  page.on("response", (r) => {
    if (r.status() >= 400) errors.push(r.status() + " " + new URL(r.url()).pathname)
  })
  const btn = (name: string) => page.getByRole("button", { name, exact: true })
  const shot = async (name: string) => {
    await page.evaluate(() => document.fonts.ready)
    await page.screenshot({ path: info.outputPath(name + ".png") })
  }
  await folio.open(page)
  await expect(btn("Try the sample")).toBeVisible()
  await shot("library")
  await btn("Try the sample").click()
  await expect(page.getByRole("heading", { name: "The Lightkeeper’s Map" })).toBeVisible()
  await expect(btn("Make audiobook")).toBeVisible()
  await shot("overview")
  await btn("Script").click()
  await expect(page.locator(".line")).toHaveCount(12)
  await shot("script")
  await btn("Play sample").click()
  await expect(btn("Close player")).toBeVisible({ timeout: 20000 })
  await expect(page.locator(".playing")).toHaveCount(1)
  await shot("playing")
  await btn("Pause").click()
  await expect(btn("Play")).toBeVisible()
  await btn("Play").click()
  await btn("Next line").click()
  await expect(page.locator(".player")).toContainText("Line 2")
  await btn("Close player").click()
  await page.locator(".line-button").nth(3).click()
  await shot("line")
  await btn("Lock").click()
  await expect(page.locator(".line .lucide-lock-keyhole")).toHaveCount(1)
  await btn("Voice cast").click()
  await expect(btn("Edit role")).toHaveCount(3)
  await shot("cast")
  await btn("Edit role").nth(1).click()
  await page.getByLabel("Voice", { exact: true }).selectOption("mesmer:bryony")
  await btn("Save role").click()
  await expect(page.getByText("Bryony")).toBeVisible()
  await btn("Pronunciations").click()
  await btn("Add word").click()
  await page.getByLabel("Original word").fill("Greyhaven")
  await page.getByLabel("Spoken spelling").fill("Gray haven")
  await btn("Save word").click()
  await expect(btn("Edit")).toBeVisible()
  await btn("Voice library").click()
  await expect(page.locator(".voicecard").first()).toBeVisible()
  await shot("voices")
  await btn("Connections").click()
  await shot("connections")
  await btn("Add connection").click()
  await btn("Generate speech").click()
  await shot("add-voice")
  await btn("OpenAI-compatible API").click()
  await page.getByLabel("Connection name").fill("Local speech")
  await page.getByLabel("Base URL").fill("http://127.0.0.1:8999/v1")
  await page.getByLabel("Model ID").fill("example")
  await page.getByLabel("Voice IDs").fill("test")
  await btn("Save connection").click()
  await expect(page.getByText("Local speech", { exact: true })).toBeVisible()
  await btn("Edit Local speech").click()
  await page.getByLabel("Base URL").fill("file:///not-a-model")
  await btn("Save connection").click()
  await expect(page.getByRole("dialog").getByRole("status")).toContainText("HTTP")
  await btn("Dismiss").click()
  await btn("Cancel").click()
  await btn("Export").click()
  await page.getByRole("button", { name: /flagged.*Check script/ }).click()
  await expect(page.locator(".line")).toHaveCount(2)
  await page.locator(".line-button").first().click()
  await expect(page.getByText("Read surrounding lines")).toBeVisible()
  await btn("Approve").click()
  await expect(page.locator(".line")).toHaveCount(1)
  await btn("Export").click()
  await shot("export")
  await page.getByText("Timed subtitles").click()
  await btn("Record & export").click()
  await expect(page.locator(".connection").getByText("Open folder")).toBeVisible({ timeout: 30000 })
  await shot("done")
  await btn("All books").click()
  await expect(page.locator(".shelf-card")).toHaveCount(1)
  await shot("shelf")
  await btn("New book").click()
  await page.getByLabel("Book text").fill("On the road to the sea.\n\n“Look!” said Mia.")
  await page.getByLabel("Title", { exact: true }).fill("Test book")
  await btn("Create book").click()
  await expect(page.getByRole("heading", { name: "Test book" })).toBeVisible()
  await page.setViewportSize({ width: 920, height: 670 })
  await shot("smaller")
  expect(errors).toEqual(["400 /api/connections"])
  expect((await stat(join(folio.home, "library.sqlite3"))).size).toBeGreaterThan(100)
})

test("OpenRouter speech lists prices, saves voices and estimates a preview before sending", async ({
  page,
  folio,
}, info) => {
  const free = "fish-audio/s3-pro:free"
  const paid = "vendor/new-model"
  const btn = (name: string) => page.getByRole("button", { name, exact: true })
  let loads = 0
  let sends = 0
  await page.route("**/api/openrouter/speech-models", (route) => {
    loads++
    return route.fulfill({
      json: {
        warning: "",
        models: [
          {
            id: free,
            name: "Fish S3 Pro Free",
            voices: [{ name: "Hannah", id: "9a9cf47702da476aa4629e2506d4a857" }],
            settings: {
              model: free,
              format: "mp3",
              instructions: true,
              price: { basis: "free", perCharacter: 0, note: "Rate limits apply." },
            },
          },
          {
            id: paid,
            name: "New Model",
            voices: [
              { name: "Reader", id: "Reader" },
              { name: "Harper", id: "en-US-Harper:Voice" },
            ],
            settings: {
              model: paid,
              format: "wav",
              instructions: false,
              checked: "2026-12-25",
              price: { basis: "character", perCharacter: 0.000013, note: "" },
            },
          },
          {
            id: "vendor/flash",
            name: "Flash",
            voices: [{ name: "Speaker", id: "Speaker" }],
            settings: {
              model: "vendor/flash",
              format: "mp3",
              instructions: true,
              price: { basis: "token", perCharacter: 0.000002, note: "Assumes four characters per token." },
            },
          },
        ],
      },
    })
  })
  await page.route("**/api/run", (route) => {
    sends++
    return route.abort()
  })
  await folio.open(page)
  await btn("Connections").click()
  await btn("Add connection").click()
  await btn("OpenRouter").click()
  await expect(page.getByLabel("Base URL")).toHaveValue("https://openrouter.ai/api/v1")
  await btn("Cancel").click()
  expect(loads).toBe(0)
  async function add() {
    await btn("Add connection").click()
    await btn("Generate speech").click()
    await btn("OpenRouter").click()
    await expect(page.getByLabel("Speech model")).toHaveValue(free)
    await expect(page.getByRole("dialog")).toContainText("Free · $0 per character")
  }
  await add()
  await page.getByLabel("API key").fill("dummy-for-temporary-library")
  await btn("Save connection").click()
  await expect(btn("Edit OpenRouter · Fish S3 Pro Free")).toBeVisible()
  await add()
  const picker = page.getByLabel("Speech model")
  await btn("Lowest price first").click()
  await expect(picker.locator("option").nth(1)).toHaveText(/Flash/)
  await picker.selectOption("vendor/flash")
  await expect(page.getByRole("dialog")).toContainText("Estimated $0.000002 per character")
  await picker.selectOption("")
  await page.getByRole("textbox", { name: /Model ID/ }).fill("unlisted/voice")
  await expect(page.getByRole("dialog")).toContainText("Price unavailable")
  await picker.selectOption(paid)
  await expect(page.getByText("$0.000013 per character · $13.00 per million", { exact: true })).toBeVisible()
  await expect(btn("Remove Hannah")).toHaveCount(0)
  await page.getByLabel("Add voice").selectOption("en-US-Harper:Voice")
  await btn("Remove Reader").click()
  await page.getByLabel("OpenRouter key").selectOption({ index: 1 })
  await page.screenshot({ path: info.outputPath("openrouter.png") })
  await btn("Save connection").click()
  await btn("Edit OpenRouter · New Model").click()
  await expect(btn("Remove Harper")).toBeVisible()
  await expect(page.getByLabel("API key")).toHaveValue("")
  await btn("Edit voice IDs").click()
  await expect(page.getByLabel("Voice IDs")).toHaveValue("en-US-Harper:Voice")
  await btn("Cancel").click()
  await btn("Voice library").click()
  await page.getByLabel("Audition text").fill("Reading at sea.")
  await page
    .locator(".voicecard")
    .filter({ hasText: paid })
    .getByRole("button", { name: "Preview voice" })
    .click()
  const dialog = page.getByRole("dialog", { name: "Use this connection?" })
  await expect(dialog).toContainText("Under $0.01 for 15 characters")
  await expect(dialog).toContainText("$0.000013 per character")
  await btn("Cancel").click()
  expect(sends).toBe(0)
})

test("blind audition keeps voices hidden, reuses recordings and lets the listener try a narrator", async ({
  page,
  folio,
}, info) => {
  const btn = (name: string) => page.getByRole("button", { name, exact: true })
  const passage = "The tide had turned. A single paper boat bobbed in the water below."
  const requests: { voice: string; text: string }[] = []
  page.on("request", (req) => {
    if (req.url().endsWith("/api/run")) requests.push(req.postDataJSON())
  })
  await folio.open(page)
  await btn("Try the sample").click()
  await expect(btn("Overview")).toBeVisible()
  await btn("Voice library").click()
  await btn("Blind audition").click()
  const dialog = page.getByRole("dialog", { name: "Blind audition" })
  await dialog.getByLabel("Voice 1").selectOption("mesmer:hugh")
  await dialog.getByLabel("Voice 2").selectOption("mesmer:hugh")
  await expect(btn("Prepare audition")).toBeDisabled()
  await dialog.getByLabel("Voice 2").selectOption("mesmer:bryony")
  await dialog.locator("textarea").fill(passage)
  await btn("Prepare audition").click()
  await expect(btn("Play A")).toBeVisible({ timeout: 20000 })
  await expect(dialog).not.toContainText(/Hugh|Bryony|Mesmer/)
  await expect(dialog).toContainText("Playback volume matched")
  const volumes = await dialog
    .locator("audio")
    .evaluateAll((elements: HTMLAudioElement[]) => elements.map((a) => a.volume))
  expect(Math.max(...volumes)).toBe(1)
  expect(Math.min(...volumes)).toBeGreaterThan(0)
  expect(requests.map((r) => [r.voice, r.text])).toEqual([
    ["mesmer:hugh", passage],
    ["mesmer:bryony", passage],
  ])
  await btn("Play A").click()
  await expect(btn("Pause A")).toBeVisible()
  await btn("Play B").click()
  await expect(btn("Play A")).toBeVisible()
  await expect(btn("Pause B")).toBeVisible()
  await page.screenshot({ path: info.outputPath("audition.png") })
  await btn("Pause B").click()
  await btn("Replay B").click()
  await expect(btn("Pause B")).toBeVisible()
  await btn("Play A then B").click()
  await expect(btn("Pause A")).toBeVisible()
  await dialog
    .locator("audio")
    .first()
    .evaluate((a: HTMLAudioElement) => (a.currentTime = a.duration - 0.25))
  await expect(btn("Pause B")).toBeVisible()
  await btn("Stop playback").click()
  await expect(btn("Play B")).toBeVisible()
  await btn("Pick B").click()
  await expect(dialog).toContainText("Hugh")
  await expect(dialog).toContainText("Bryony")
  await btn("Shuffle again").click()
  await expect(dialog).not.toContainText(/Hugh|Bryony|Mesmer/)
  await btn("Reveal voices").click()
  await btn("Pick A").click()
  const winner = await dialog.locator(".favorite p").innerText()
  await btn("Try as narrator").click()
  await expect(page.getByLabel("Voice", { exact: true })).toHaveValue(
    winner.includes("Hugh") ? "mesmer:hugh" : "mesmer:bryony",
  )
  await btn("Cancel").click()
  await btn("Voice cast").click()
  await expect(page.locator(".cast-row").filter({ hasText: "Narrator" })).toContainText("Edwin")
  expect(requests).toHaveLength(2)
})

test("blind audition defaults to Breeze and Fish and respects a declined provider", async ({
  page,
  folio,
}) => {
  const btn = (name: string) => page.getByRole("button", { name, exact: true })
  let attempts = 0
  await page.route("**/api/run", (route) => {
    attempts++
    return route.abort()
  })
  await page.route("**/api/setup", async (route) => {
    const response = await route.fetch()
    const setup = await response.json()
    setup.voices = [
      { id: "mesmer:edwin", name: "Edwin", engine: "mesmer", available: true },
      { id: "fish:hollis", name: "Hollis", engine: "fish", available: true },
      { id: "breeze:reader", name: "Reader", engine: "breeze", available: true },
      { id: "external:sample:test", name: "Test", engine: "Example", available: true },
    ]
    setup.connections.push({ id: "sample", kind: "speech", name: "Example" })
    await route.fulfill({ response, json: setup })
  })
  await folio.open(page)
  await expect(page.getByText("3 local voices ready")).toBeVisible()
  await btn("Voice library").click()
  await page.getByLabel("Audition text").fill("That night, somewhere across the valley, a dog barked.")
  await btn("Blind audition").click()
  const dialog = page.getByRole("dialog", { name: "Blind audition" })
  await expect(dialog.getByLabel("Voice 1")).toHaveValue("breeze:reader")
  await expect(dialog.getByLabel("Voice 2")).toHaveValue("fish:hollis")
  await expect(dialog.locator("textarea")).toHaveValue(/across the valley/)
  await dialog.getByLabel("Voice 1").selectOption("external:sample:test")
  await btn("Prepare audition").click()
  const confirmation = page.getByRole("dialog", { name: "Use this connection?" })
  await expect(confirmation).toContainText("Your preview text will be sent.")
  await confirmation.getByRole("button", { name: "Cancel" }).click()
  await expect(btn("Prepare audition")).toBeEnabled()
  expect(attempts).toBe(0)
})

test("book overview can make a book without visiting the editor", async ({ page, folio }, info) => {
  const btn = (name: string) => page.getByRole("button", { name, exact: true })
  const errors: string[] = []
  page.on("pageerror", (e) => errors.push(String(e)))
  await page.setViewportSize({ width: 900, height: 640 })
  await folio.open(page)
  await expect(page.getByRole("button", { name: /Compare voices/ })).toBeInViewport({ ratio: 1 })
  await expect(btn("Try the sample")).toBeInViewport({ ratio: 1 })
  await page.screenshot({ path: info.outputPath("start-small.png") })
  await btn("Try the sample").click()
  await expect(btn("Play sample")).toBeInViewport()
  await expect(btn("Make audiobook")).toBeInViewport()
  await page.screenshot({ path: info.outputPath("compact.png") })
  await btn("One voice").click()
  await expect(btn("One voice")).toHaveAttribute("aria-pressed", "true")
  await btn("Voice cast").click()
  await expect(page.getByText("One voice is on.")).toBeVisible()
  await btn("Change on Overview").click()
  await btn("Compare voices").click()
  const dialog = page.getByRole("dialog", { name: "Blind audition" })
  await expect(dialog.locator("textarea")).toHaveValue(/Greyhaven/)
  await dialog.getByLabel("Voice 1").selectOption("mesmer:hugh")
  await dialog.getByLabel("Voice 2").selectOption("mesmer:bryony")
  await btn("Prepare audition").click()
  await btn("Pick A").click({ timeout: 20000 })
  await btn("Use as narrator").click()
  const narrator = page.getByLabel("Narrator", { exact: true })
  await expect(narrator).toHaveValue(/mesmer:(hugh|bryony)/)
  await btn("Play sample").click()
  await expect(btn("Pause")).toBeVisible({ timeout: 20000 })
  await btn("Close player").click()
  await btn("Full cast").click()
  await btn("Cancel").click()
  await expect(btn("One voice")).toHaveAttribute("aria-pressed", "true")
  await btn("Full cast").click()
  await btn("Change voices").click()
  await expect(btn("Full cast")).toHaveAttribute("aria-pressed", "true")
  await btn("Make audiobook").click()
  await expect(page.locator(".bookFile")).toBeVisible({ timeout: 30000 })
  await expect(page.locator(".bookFile").getByRole("button", { name: "Open folder" })).toBeVisible()
  await page.screenshot({ path: info.outputPath("saved.png") })
  expect(errors).toEqual([])
})

test("comparison from the library sets a local narrator for a newly pasted book", async ({ page, folio }) => {
  const btn = (name: string) => page.getByRole("button", { name, exact: true })
  await folio.open(page)
  await page.getByRole("button", { name: /Compare voices/ }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Voice 1").selectOption("mesmer:hugh")
  await dialog.getByLabel("Voice 2").selectOption("mesmer:bryony")
  await dialog.locator("textarea").fill("Soon, the moon would rise.")
  await btn("Prepare audition").click()
  await btn("Pick A").click({ timeout: 20000 })
  const winner = await dialog.locator(".favorite p").innerText()
  await btn("Use for new books").click()
  await expect(dialog).toHaveCount(0)
  await btn("Paste text").click()
  await page.getByLabel("Book text").fill("The gate was gone. The garden was gone, too.")
  await btn("Create book").click()
  await expect(page.getByLabel("Narrator", { exact: true })).toHaveValue(
    winner.includes("Hugh") ? "mesmer:hugh" : "mesmer:bryony",
  )
  await btn("Script").click()
  await expect(page.locator(".line")).toHaveCount(1)
  await btn("Voice library").click()
  await btn("Reset narrator").click()
  await expect(page.getByText("New books use", { exact: false })).toHaveCount(0)
  await btn("Overview").click()
  await expect(page.getByLabel("Narrator", { exact: true })).toHaveValue(
    winner.includes("Hugh") ? "mesmer:hugh" : "mesmer:bryony",
  )
})
