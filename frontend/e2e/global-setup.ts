// Prepares the isolated _e2e database before the API and the web server start
// (they are project servers, which Playwright starts after this file).
// Never run at the same time as the backend test suite: both use the test PostgreSQL server.
import { execFileSync } from "node:child_process";
import { resolve } from "node:path";
import {
  BACKEND_DIR,
  DB_NAME,
  PG_CONTAINER,
  PG_USER,
  PYTHON,
  REDIS_CONTAINER,
  REDIS_DB,
  apiEnv,
  assertE2eDatabase,
} from "./stack";

function run(file: string, args: string[], options: { cwd?: string; env?: Record<string, string> } = {}): string {
  return execFileSync(file, args, {
    cwd: options.cwd,
    env: options.env ? { ...process.env, ...options.env } : process.env,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
}

function psql(sql: string) {
  run("docker", ["exec", PG_CONTAINER, "psql", "-v", "ON_ERROR_STOP=1", "-U", PG_USER, "-d", "postgres", "-c", sql]);
}

export default function globalSetup() {
  const name = assertE2eDatabase();
  if (name !== DB_NAME) throw new Error("The browser-test database name changed unexpectedly.");

  // A fresh database for every run: only the _e2e one, checked above.
  psql(`DROP DATABASE IF EXISTS ${DB_NAME} WITH (FORCE)`);
  psql(`CREATE DATABASE ${DB_NAME}`);
  run("docker", ["exec", REDIS_CONTAINER, "redis-cli", "-n", String(REDIS_DB), "FLUSHDB"]);

  const env = apiEnv();
  run(PYTHON, ["-m", "alembic", "upgrade", "head"], { cwd: BACKEND_DIR, env });

  const output = run(PYTHON, ["-B", resolve(import.meta.dirname, "bootstrap_e2e_admin.py")], { cwd: BACKEND_DIR, env });
  const last = output.trim().split(/\r?\n/).pop() ?? "";
  const admin = JSON.parse(last) as { email: string; password: string };
  // Kept in memory only; Playwright passes the environment to the test workers.
  process.env.E2E_ADMIN_EMAIL = admin.email;
  process.env.E2E_ADMIN_PASSWORD = admin.password;
}
