import { defineConfig } from "@playwright/test";
import { API_ORIGIN, API_PORT, BACKEND_DIR, FRONTEND_DIR, PYTHON, WEB_ORIGIN, WEB_PORT, apiEnv } from "./e2e/stack";

// Browser tests against the real backend on the isolated _e2e stack (see e2e/stack.ts).
// The servers belong to the "seed" project so that they start after the global set-up has
// prepared the database. Every test signs in itself: no saved login state is shared.
const servers = [
  {
    name: "api",
    command: `"${PYTHON}" -B -m uvicorn cmam_dhrs.main:create_app --factory --host 127.0.0.1 --port ${API_PORT} --no-access-log`,
    cwd: BACKEND_DIR,
    env: apiEnv(),
    url: `${API_ORIGIN}/health/ready`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
  {
    name: "web",
    command: `node node_modules/vite/bin/vite.js --port ${WEB_PORT} --strictPort`,
    cwd: FRONTEND_DIR,
    env: { API_PROXY_TARGET: API_ORIGIN, PORT: String(WEB_PORT), VITE_CACHE_DIR: "node_modules/.vite-e2e" },
    url: WEB_ORIGIN,
    reuseExistingServer: false,
    timeout: 60_000,
  },
];

const sizes = {
  phone: { width: 360, height: 800 },
  tablet: { width: 768, height: 1024 },
  desktop: { width: 1366, height: 768 },
};

export default defineConfig({
  testDir: "./e2e",
  globalSetup: "./e2e/global-setup.ts",
  // One shared database: tests run one after another.
  workers: 1,
  fullyParallel: false,
  forbidOnly: true,
  retries: 0,
  // Generous waits: the demo laptop also runs other projects, and a busy CPU slows the API.
  timeout: 120_000,
  expect: { timeout: 30_000 },
  reporter: [["list"]],
  outputDir: "./test-results",
  use: {
    baseURL: WEB_ORIGIN,
    browserName: "chromium",
    locale: "en-GB",
    timezoneId: "Africa/Lagos",
    serviceWorkers: "block",
    trace: "retain-on-failure",
  },
  projects: [
    { name: "seed", testMatch: /seed\.setup\.ts/, webServer: servers },
    ...Object.entries(sizes).map(([name, viewport]) => ({
      name,
      testMatch: /.*\.spec\.ts/,
      dependencies: ["seed"],
      use: { viewport, hasTouch: name !== "desktop", isMobile: name === "phone" },
    })),
  ],
});
