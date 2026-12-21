import assert from "node:assert/strict";
import { chromium } from "@playwright/test";
import { AxeBuilder } from "@axe-core/playwright";
import { preview } from "vite";

// Run against the built Pages artifact, including the repository subpath.
const base = "/WinterHacks_AWS_2026_Hacakthon/";
const server = await preview({
  base, configFile: false,
  preview: { host: "localhost", port: 5192, strictPort: true },
});
let browser;
try {
  browser = await chromium.launch({ channel: process.env.BROWSER_CHANNEL });
  for (const width of [390, 1440]) {
    const context = await browser.newContext({
      viewport: { width, height: 850 },
      reducedMotion: width === 390 ? "reduce" : "no-preference",
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      if (["xhr", "fetch"].includes(request.resourceType())) errors.push(request.url());
    });
    await page.goto("http://localhost:5192" + base);
    await page.locator(".skip-link").first().waitFor({ state: "attached" });
    await page.keyboard.press("Tab");
    await page.keyboard.press("Enter");
    await page.waitForURL("**#/app**");
    await page.reload();
    const guide = page.locator(".guide");
    await guide.waitFor();
    const audit = await new AxeBuilder({ page }).analyze();
    assert.deepEqual(audit.violations.map(v => v.id), []);

    assert.equal(await page.getByText("Live Data", { exact: true }).count(), 0);
    await page.locator(".skip-link").first().focus();
    await page.keyboard.press("Enter");
    assert.equal(await page.evaluate(() => document.activeElement.id), "main-content");
    assert.equal(new URL(page.url()).hash, "#/app");
    for (let i = 0; i < 8; i++) {
      const text = (await guide.innerText()).toLowerCase();
      assert.ok(text.includes(`step ${i + 1} of 8`));
      if (i >= 6) assert.ok(text.includes("delivered 50"));
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      if (i < 7) await guide.locator("button").first().click();
    }
    await guide.getByText("Reset demo").click();
    assert.match(await guide.innerText(), /Available 50/);
    assert.deepEqual(errors, []);
    console.log("Pages walkthrough passed at", width);
    await context.close();
  }
} finally {
  await browser?.close();
  server.httpServer.close();
}
