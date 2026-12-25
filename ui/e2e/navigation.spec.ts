import { expect, type Page } from "@playwright/test"
import { test as base } from "./folio"

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true })
const sample = "The Lightkeeper’s Map"
const other = "A Quiet Night"

const test = base.extend({
  page: async ({ page, folio }, use) => {
    await folio.open(page)
    await button(page, "Try the sample").click()
    await expect(page.locator("h1")).toHaveText(sample)
    await button(page, "All books").click()
    await button(page, "New book").click()
    const dialog = page.getByRole("dialog")
    await dialog.getByLabel("Book text").fill("An owl landed on the pier.")
    await dialog.getByLabel("Title").fill(other)
    await button(page, "Create book").click()
    await expect(page.locator("h1")).toHaveText(other)
    await button(page, "All books").click()
    await expect(page.getByRole("heading", { name: sample })).toBeVisible()
    await use(page)
  },
})

// Hold the real, parsed response so we can wait for its consumer and React to render after release.
async function delayResponse(page: Page, pattern: RegExp, click: () => Promise<void>) {
  const gate = await page.evaluateHandle((source) => {
    const match = new RegExp(source)
    const json = Response.prototype.json
    const hold = Promise.withResolvers<void>()
    const state = { waiting: false, release: hold.resolve }
    Response.prototype.json = async function () {
      if (!match.test(this.url)) return json.call(this)
      Response.prototype.json = json
      const data = await json.call(this)
      state.waiting = true
      await hold.promise
      return data
    }
    return state
  }, pattern.source)
  await click()
  await expect.poll(() => gate.evaluate((state) => state.waiting), { timeout: 20000 }).toBe(true)
  return () =>
    gate.evaluate(async (state) => {
      state.release()
      await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
    })
}

async function openOther(page: Page) {
  await page.getByRole("heading", { name: other }).click()
  await expect(page.locator("h1")).toHaveText(other)
}

test("a late book response cannot replace the more recently opened book", async ({ page }) => {
  const release = await delayResponse(page, /\/api\/books\/[^/?]+$/, () =>
    page.getByRole("heading", { name: sample }).click(),
  )
  await openOther(page)
  await release()
  await expect(page.locator("h1")).toHaveText(other)
})

for (const [action, destination] of [
  ["Play sample", "Library"],
  ["Record chapter 1", other],
] as const) {
  test(`${action} cannot start playback after navigating to ${destination}`, async ({ page }) => {
    await page.getByRole("heading", { name: sample }).click()
    let mediaRequests = 0
    page.on("request", (request) => {
      if (new URL(request.url()).pathname.startsWith("/media/")) mediaRequests++
    })
    const release = await delayResponse(page, /\/lines\?[^#]*\bchapter=/, () => button(page, action).click())
    await button(page, "All books").click()
    if (destination === other) await openOther(page)
    await expect(page.locator("h1")).toHaveText(destination)
    await release()
    await expect(button(page, "Close player")).toBeHidden()
    expect(mediaRequests).toBe(0)
  })
}
