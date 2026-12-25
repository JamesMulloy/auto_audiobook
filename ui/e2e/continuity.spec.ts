import { expect, type Page } from "@playwright/test"
import { test } from "./folio"

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true })

async function createBook(page: Page, title: string, text: string) {
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Book text").fill(text)
  await dialog.getByLabel("Title").fill(title)
  await button(page, "Create book").click()
  await expect(page.getByRole("heading", { name: title, exact: true })).toBeVisible()
}

test.beforeEach(async ({ page, folio }) => {
  await folio.open(page)
  await button(page, "Paste text").click()
  await createBook(page, "First Crossing", "The ferry left before dawn.")
})

test("Reuse cast compares the narrator and persists the applied performance", async ({ page }) => {
  await button(page, "Voice cast").click()
  const edit = page
    .locator(".cast-row")
    .filter({ hasText: "Narrator" })
    .getByRole("button", { name: "Edit role" })
  await edit.click()
  const role = page.getByRole("dialog", { name: "Edit role" })
  const voice = role.getByLabel("Voice", { exact: true })
  await voice.selectOption("mesmer:maeve")
  await role.getByRole("slider").fill("1.15")
  await role.getByLabel("Direction").fill("Bright and brisk")
  await button(page, "Save role").click()
  await expect(role).toBeHidden()

  await button(page, "All books").click()
  await button(page, "New book").click()
  await createBook(page, "Return Crossing", "The last ferry sailed at dusk.")
  await button(page, "Voice cast").click()
  await button(page, "Reuse cast").click()
  const transfer = page.getByRole("dialog", { name: "Reuse cast" })
  await transfer.getByLabel("Source book").selectOption({ label: "First Crossing" })
  const narrator = transfer.getByRole("checkbox", { name: "Narrator" })
  await expect(narrator).toBeChecked()
  await expect(transfer.locator(".transfer-settings > span")).toHaveText([
    /Current\s*Edwin · 1×\s*No direction/,
    /Proposed\s*Maeve · 1\.15×\s*Bright and brisk/,
  ])
  await narrator.uncheck()
  await expect(button(page, "Apply cast")).toBeDisabled()
  await narrator.check()
  await button(page, "Apply cast").click()
  await expect(transfer).toBeHidden()

  await page.reload()
  await page.getByRole("heading", { name: "Return Crossing" }).click()
  await button(page, "Voice cast").click()
  await edit.click()
  await expect(voice).toHaveValue("mesmer:maeve")
  await expect(role.getByRole("slider")).toHaveValue("1.15")
  await expect(role.getByLabel("Direction")).toHaveValue("Bright and brisk")
})

test("Copy notes selects only visible notes as Markdown when the clipboard is unavailable", async ({
  page,
}) => {
  await button(page, "Notebook").click()
  async function addNote(title: string, body: string, actor: string) {
    await button(page, "Add note").click()
    const dialog = page.getByRole("dialog", { name: "Add note" })
    await dialog.getByLabel("Title").fill(title)
    await dialog.getByLabel("Cast member").selectOption({ label: actor })
    await dialog.getByLabel("Note", { exact: true }).fill(body)
    await button(page, "Save note").click()
    await expect(page.getByRole("heading", { name: title })).toBeVisible()
  }
  await addNote("Sound", "Keep the bell faint.", "Whole book")
  await addNote("Pacing", "Pause before dawn.", "Narrator")
  await page.getByLabel("Filter by cast member").selectOption({ label: "Narrator" })
  await expect(page.getByText("1 of 2 notes shown")).toBeVisible()
  await page.evaluate(() => {
    Object.defineProperty(navigator, "clipboard", { value: undefined })
  })
  await button(page, "Copy notes").click()
  const field = page.getByLabel("Production notes in Markdown")
  const markdown = "# First Crossing — Production notes\n\n## Narrator\n\n### Pacing\n\nPause before dawn."
  await expect(field).toHaveValue(markdown)
  await expect(field).toHaveJSProperty("selectionStart", 0)
  await expect(field).toHaveJSProperty("selectionEnd", markdown.length)
})
