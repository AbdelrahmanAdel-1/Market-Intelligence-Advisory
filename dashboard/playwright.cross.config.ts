import { defineConfig, devices } from "@playwright/test";
import base from "./playwright.config";

/**
 * The main journeys, the guided demo and Dalil in Firefox and WebKit, plus an iPhone-size screen in Arabic (WebKit).
 * `npx playwright test -c playwright.cross.config.ts`. WebKit cannot sign in to a production build served over plain
 * http://localhost (the session cookie is Secure); run the WebKit projects against `next dev` or HTTPS.
 * WebKit in Playwright is not Safari on a real iPhone: it shares
 * the engine, not the device (touch hardware, the real Safari toolbar, iOS fonts and memory limits are not tested).
 */
const SIGNED_IN = { storageState: "e2e/.auth/user.json" };
const MAIN = [/journeys\.spec\.ts/, /demo\.spec\.ts/, /dalil\.spec\.ts/];

export default defineConfig({
  ...base,
  projects: [
    { name: "setup", testMatch: /auth\.setup\.ts/ },
    { name: "firefox", testMatch: MAIN, dependencies: ["setup"], use: { ...devices["Desktop Firefox"], viewport: { width: 1440, height: 900 }, ...SIGNED_IN } },
    { name: "webkit", testMatch: MAIN, dependencies: ["setup"], use: { ...devices["Desktop Safari"], viewport: { width: 1440, height: 900 }, ...SIGNED_IN } },
    { name: "iphone-ar", testMatch: /mobile-ar\.spec\.ts/, dependencies: ["setup"], use: { ...devices["iPhone 13"], locale: "ar-EG", ...SIGNED_IN } },
    // The same phone screen in Chromium: it can sign in to the production build (see docs/bug-hunt.md, Secure cookie).
    { name: "phone-ar-chromium", testMatch: /mobile-ar\.spec\.ts/, dependencies: ["setup"], use: { ...devices["iPhone 13"], browserName: "chromium", locale: "ar-EG", ...SIGNED_IN } },
  ],
});
