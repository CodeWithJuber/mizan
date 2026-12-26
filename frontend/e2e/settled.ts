import type { Page } from "@playwright/test";

/** Waits for running transitions: a scan taken while a button fades in reads its half-way
 * colours, and one taken while a menu closes sees its focus guards. */
export async function settled(page: Page) {
  await page.evaluate(async () => {
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
    const finite = document.getAnimations().filter((a) => a.effect?.getComputedTiming().iterations !== Infinity);
    await Promise.allSettled(finite.map((a) => a.finished));
  });
}
