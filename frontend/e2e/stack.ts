// The isolated browser-test stack. Never the development database or the backend test database:
// its own database (name ending in _e2e) on the test PostgreSQL server, its own Redis database,
// its own API and web ports, and its own login limits and CORS origin.
import { randomBytes } from "node:crypto";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));

export const FRONTEND_DIR = resolve(here, "..");
export const BACKEND_DIR = resolve(here, "..", "..", "backend");
export const PYTHON = resolve(BACKEND_DIR, ".venv", "Scripts", "python.exe");

export const API_PORT = 8011;
export const WEB_PORT = 5183;
export const WEB_ORIGIN = `http://localhost:${WEB_PORT}`;
export const API_ORIGIN = `http://127.0.0.1:${API_PORT}`;

export const DB_NAME = "cmam_dhrs_e2e";
export const PG_CONTAINER = "cmam-dhrs-test-postgres-test-1";
export const PG_USER = "cmam_test";
export const REDIS_CONTAINER = "cmam-dhrs-test-redis-test-1";
export const REDIS_DB = 7; // the backend test suite uses database 0
export const DATABASE_URL = `postgresql+asyncpg://${PG_USER}:test_only_password@127.0.0.1:55433/${DB_NAME}`;
export const REDIS_URL = `redis://127.0.0.1:6380/${REDIS_DB}`;

/** Refuses to go on unless the database name ends in _e2e. */
export function assertE2eDatabase(url: string = DATABASE_URL): string {
  const name = new URL(url.replace("+asyncpg", "")).pathname.replace(/^\//, "");
  if (!name.endsWith("_e2e")) {
    throw new Error(`Refusing to run the browser tests: the database "${name}" does not end in _e2e.`);
  }
  return name;
}

// One random key per run, for this API only.
const secret = randomBytes(32).toString("hex");

/** Environment of the API for this stack only. Values here override backend/.env. */
export function apiEnv(): Record<string, string> {
  return {
    APP_ENV: "test",
    DEBUG: "false",
    DATABASE_URL,
    REDIS_URL,
    REDIS_REQUIRED: "true",
    SECRET_KEY: process.env.E2E_SECRET_KEY ?? secret,
    CORS_ORIGINS: JSON.stringify([WEB_ORIGIN]),
    AUTH_COOKIE_SECURE: "false",
    AUTH_COOKIE_SAMESITE: "strict",
    // Every test signs in itself, so the limits are raised for this stack only.
    AUTH_LOGIN_ACCOUNT_LIMIT: "1000",
    AUTH_LOGIN_IP_LIMIT: "5000",
    AUTH_RATE_LIMIT_PREFIX: "cmam:e2e:auth:login",
    LOG_LEVEL: "WARNING",
    // The demo laptop runs other projects too: a slow database step waits up to 30 s here.
    INFRASTRUCTURE_TIMEOUT_SECONDS: "30",
    // One-minute access tokens, so that the session journeys cross a real expiry and every
    // longer test refreshes its session as a person's would.
    JWT_ACCESS_TOKEN_TTL_MINUTES: "1",
    PYTHONDONTWRITEBYTECODE: "1",
  };
}
