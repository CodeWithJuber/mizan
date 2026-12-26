import type { Page } from "@playwright/test";

// The settings menu: links beside the page on a desktop, one "Settings page" picker on a phone.

function picker(page: Page) {
  return page.getByRole("combobox", { name: "Settings page" });
}

// The layout's own breakpoint (md, 768 px): the picker loads after the first paint, so
// asking whether it is visible yet would race it.
function onPhone(page: Page) {
  return (page.viewportSize()?.width ?? 1280) < 768;
}

/** The names of the pages the menu offers, in order. */
export async function settingsPages(page: Page): Promise<string[]> {
  if (onPhone(page)) {
    await picker(page).click();
    const options = page.getByRole("option");
    await options.first().waitFor();
    const names = await options.allInnerTexts();
    await page.keyboard.press("Escape");
    return names.map((name) => name.trim());
  }
  const links = page.getByRole("navigation", { name: "Settings" }).getByRole("link");
  return (await links.allInnerTexts()).map((name) => name.trim());
}

/** Opens a settings page from the menu, as a person would on this screen. */
export async function openSettingsPage(page: Page, name: string) {
  if (onPhone(page)) {
    await picker(page).click();
    await page.getByRole("option", { name, exact: true }).click();
    return;
  }
  await page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name, exact: true }).click();
}
