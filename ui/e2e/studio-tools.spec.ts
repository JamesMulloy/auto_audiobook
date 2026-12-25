import { expect, type Page } from "@playwright/test"
import { test } from "./folio"

function button(page: Page, name: string) {
  return page.getByRole("button", { name, exact: true })
}

test.beforeEach(async ({ page, folio }) => {
  await folio.open(page)
  await button(page, "Try the sample").click()
  await expect(button(page, "Overview")).toBeVisible()
})

test("Overview plays a selected scene", async ({ page }) => {
  await button(page, "Choose scene").click()
  const picker = page.getByRole("dialog", { name: "Choose a scene" })
  await picker.getByRole("button", { name: "Play scene" }).first().click()
  await expect(page.locator(".player")).toBeVisible({ timeout: 20000 })
})

test("the recording check opens the selected issue in the Script editor", async ({ page }) => {
  await button(page, "Export").click()
  await button(page, "Check recordings").click()
  const report = page.getByRole("dialog", { name: "Check recordings" })
  const issue = report.getByRole("listitem").nth(1)
  const line = (await issue.innerText()).match(/Line \d+/)?.[0]
  expect(line).toBeTruthy()
  await issue.getByRole("button", { name: "Open line" }).click()
  const editor = page.getByRole("dialog", { name: line, exact: true })
  await expect(editor.getByLabel("Script text")).toHaveValue(/\S/)
})

test("Find names prefills the pronunciation editor with the chosen name", async ({ page }) => {
  await button(page, "Pronunciations").click()
  await button(page, "Find names").click()
  await button(page, "Add pronunciation for Greyhaven").click()
  await expect(page.getByLabel("Original word")).toHaveValue("Greyhaven")
})

test("the library remembers pinning and unpinning the sample", async ({ page }) => {
  await button(page, "All books").click()
  const pin = button(page, "Pin The Lightkeeper’s Map")
  const unpin = button(page, "Unpin The Lightkeeper’s Map")
  await pin.click()
  await expect(unpin).toBeVisible()
  await page.reload()
  await unpin.click()
  await expect(pin).toBeVisible()
  await page.reload()
  await expect(pin).toBeVisible()
})
