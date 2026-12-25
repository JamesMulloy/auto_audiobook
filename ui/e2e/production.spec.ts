import { expect, type Page } from "@playwright/test"
import { test as base } from "./folio"

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true })

const test = base.extend({
  page: async ({ page, folio }, use) => {
    await folio.open(page)
    await button(page, "Try the sample").click()
    await expect(button(page, "Overview")).toBeVisible()
    await use(page)
  },
})

test("Library combines metadata and recording filters and retains sort when clearing", async ({ page }) => {
  await button(page, "Script").click()
  await button(page, "Record line 1").click()
  await expect(button(page, "Play line 1")).toBeVisible({ timeout: 20000 })
  await button(page, "All books").click()
  await button(page, "New book").click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Book text").fill("An owl landed on the pier.")
  await dialog.getByLabel("Title").fill("A Quiet Night")
  await dialog.getByText("Book details and reading style").click()
  await dialog.getByLabel("Author").fill("Zoe Lake")
  await dialog.getByLabel("Series").fill("Harbor Tales")
  await button(page, "Create book").click()
  await button(page, "All books").click()

  const titles = page.locator(".shelf-card h3")
  const sort = page.getByLabel("Sort books by")
  const status = page.getByLabel("Recording status")
  const search = page.getByRole("searchbox")
  const sample = "The Lightkeeper’s Map"
  await sort.selectOption("progress")
  await expect(titles).toHaveText([sample, "A Quiet Night"])
  await sort.selectOption("title")
  await expect(titles).toHaveText(["A Quiet Night", sample])
  await status.selectOption("In progress")
  await expect(titles).toHaveText([sample])
  await search.fill(" HARBOR   zoe quiet ")
  await expect(titles).toHaveCount(0)
  await status.selectOption("Not started")
  await expect(titles).toHaveText(["A Quiet Night"])
  await status.selectOption("Recorded")
  await button(page, "Clear filters").click()
  await expect(search).toBeFocused()
  await expect(sort).toHaveValue("title")
  await expect(titles).toHaveText(["A Quiet Night", sample])
})

test("Script shortcuts respect typing and save advances when a search match disappears", async ({ page }) => {
  await button(page, "Script").click()
  const rows = page.locator(".line-button")
  await expect(rows.first()).toBeVisible()
  await page.keyboard.press("j")
  await expect(rows.first()).toBeFocused()
  await page.keyboard.press("j")
  await expect(rows.nth(1)).toBeFocused()
  await page.keyboard.press("k")
  await expect(rows.first()).toBeFocused()
  await page.keyboard.press("/")
  const search = page.getByRole("searchbox", { name: "Search book" })
  await expect(search).toBeFocused()
  await page.keyboard.type("jk/")
  await expect(search).toHaveValue("jk/")
  const original = page.waitForResponse((response) => {
    const url = new URL(response.url())
    return url.pathname.endsWith("/lines") && url.searchParams.get("q") === "twenty years"
  })
  await search.fill("twenty years")
  await expect(rows).toHaveCount(2)
  const response = await original
  const results = response.url()
  const bothMatches = await response.json()
  await rows.first().press("Enter")
  const text = page.getByLabel("Script text")
  await expect(text).toHaveValue(/Greyhaven/)
  await text.fill("The lighthouse had been dark for decades.")
  await expect(button(page, "Next passage")).toBeDisabled()
  async function holdResults() {
    const gate = Promise.withResolvers<void>()
    await page.route(
      results,
      async (route) => {
        await gate.promise
        await route.continue()
      },
      { times: 1 },
    )
    return gate.resolve
  }
  const release = await holdResults()
  await button(page, "Save & next").click()
  await expect(text).toHaveValue(/light began to turn/)
  await expect(rows).toHaveCount(0)
  await page.keyboard.press("Escape")
  await expect(text).toBeHidden()
  release()
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toBeFocused()

  async function backgroundRefresh(assistantRevision: number) {
    await page.route("**/api/status", (route) => route.fulfill({ json: { assistantRevision } }), { times: 1 })
  }
  // A background edit restores the first match. Follow the dismissed line to its new row.
  await page.route(results, (route) => route.fulfill({ json: bothMatches }), { times: 1 })
  await backgroundRefresh(1)
  await expect(rows).toHaveCount(2)
  await expect(rows.nth(1)).toBeFocused()

  // Removing the focused match falls back to the nearest remaining row.
  const firstOnly = { total: 1, items: bothMatches.items.slice(0, 1) }
  await page.route(results, (route) => route.fulfill({ json: firstOnly }), { times: 1 })
  await backgroundRefresh(2)
  await expect(rows).toHaveCount(1)
  await expect(rows.first()).toContainText("Greyhaven")
  await expect(rows.first()).toBeFocused()

  const resume = await holdResults()
  await backgroundRefresh(3)
  await expect(rows).toHaveCount(0)
  await search.focus()
  resume()
  await expect(rows).toHaveCount(1)
  await expect(search).toBeFocused()
})

test("a dialogue comparison winner can be heard with draft settings and cancelled", async ({ page }) => {
  await button(page, "Voice cast").click()
  const role = page.locator(".cast-row").filter({ hasText: "Tomas" })
  const edit = role.getByRole("button", { name: "Edit role" })
  await edit.click()
  const dialog = page.getByRole("dialog", { name: "Edit role" })
  const voice = dialog.getByLabel("Voice", { exact: true })
  const original = await voice.inputValue()
  const search = dialog.getByRole("searchbox")
  await search.fill("missing dialogue")
  await expect(dialog).toContainText("No matching lines")
  await expect(button(page, "Hear line")).toBeDisabled()
  await expect(button(page, "Compare voices")).toBeDisabled()
  await search.fill("brass key")
  const passage = dialog.locator("p.serif")
  await expect(passage).toContainText("Try the brass key")
  const line = await passage.innerText()
  await dialog.getByLabel("Direction").fill("Quietly")
  await dialog.getByRole("slider").fill("1.15")
  await button(page, "Compare voices").click()
  const audition = page.getByRole("dialog", { name: "Blind audition" })
  await expect(audition.locator("textarea")).toHaveValue(line)
  const [first, second] = ["mesmer:hugh", "mesmer:bryony", "mesmer:maeve"].filter((v) => v !== original)
  await audition.getByLabel("Voice 1").selectOption(first)
  await audition.getByLabel("Voice 2").selectOption(second)
  await button(page, "Prepare audition").click()
  await button(page, "Pick A").click({ timeout: 20000 })
  const winner = await audition.locator(".favorite p").innerText()
  const chosen = "mesmer:" + winner.split(" · ")[0].toLowerCase()
  await button(page, "Try as Tomas").click()
  await expect(voice).toHaveValue(chosen)
  const preview = page.waitForRequest("**/api/run")
  await button(page, "Hear line").click()
  expect((await preview).postDataJSON()).toMatchObject({
    kind: "preview",
    actor: "Tomas",
    voice: chosen,
    text: line,
    rate: 1.15,
    direction: "Quietly",
    line: expect.anything(),
  })
  await expect(page.locator(".player p")).toHaveText(line, { timeout: 20000 })
  await button(page, "Cancel").click()
  await edit.click()
  await expect(voice).toHaveValue(original)
  await expect(dialog.getByLabel("Direction")).not.toHaveValue("Quietly")
})

test("Export preflight updates the chapter workload and skips audio for script files", async ({ page }) => {
  await button(page, "Export").click()
  const summary = page.getByRole("group", { name: "Export preflight" })
  await expect(summary).toContainText("left to record")
  const whole = await summary.innerText()
  await page.getByLabel("Export selection").selectOption({ index: 1 })
  await expect(summary).not.toHaveText(whole)
  await expect(summary).toContainText("12 left to record")
  await page.getByRole("checkbox", { name: /M4B/ }).uncheck()
  await expect(button(page, "Export files")).toBeDisabled()
  await page.getByRole("checkbox", { name: /CSV/ }).check()
  await expect(summary).toContainText("Script only · No recording or speech charges")
  await expect(summary).not.toContainText("Runtime")
  await expect(button(page, "Export files")).toBeEnabled()
})
