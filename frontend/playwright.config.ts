import { defineConfig, devices } from "@playwright/test";

/*
 * Browser tests against the real stack: a throwaway database (samity_khata_e2e,
 * re-seeded every run), the FastAPI app on :8010, and Vite on :5174.
 * Postgres and the embedding service come from `docker compose up -d db embedding`.
 */
const API_PORT = 8010;
const WEB_PORT = 5174;
const backendEnv = {
  DB_NAME: "samity_khata_e2e",
  COOKIE_SECURE: "false",
  RATE_LIMIT_ENABLED: "false",
  FRONTEND_URL: `http://localhost:${WEB_PORT}`,
  API_PUBLIC_URL: `http://localhost:${WEB_PORT}`, // the payment callback goes through the Vite proxy
  PAYMENT_PROVIDER: "fake",
  PYTHONUTF8: "1",
};

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  fullyParallel: false, // the tests share one seeded database
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] } },
    { name: "phone", use: { ...devices["Pixel 7"] }, testMatch: /collector\.spec\.ts/ },
  ],
  webServer: [
    {
      command: `uv run python -m scripts.e2e_reset && uv run uvicorn app.main:app --port ${API_PORT}`,
      cwd: "../backend",
      env: backendEnv,
      url: `http://localhost:${API_PORT}/health`,
      timeout: 300_000,
      reuseExistingServer: false,
    },
    {
      command: `npx vite --port ${WEB_PORT} --strictPort`,
      env: { VITE_API_PROXY_TARGET: `http://localhost:${API_PORT}` },
      url: `http://localhost:${WEB_PORT}`,
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
});
