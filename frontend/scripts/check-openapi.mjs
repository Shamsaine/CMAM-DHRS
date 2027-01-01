// Fails when frontend/openapi.json differs from what the backend code produces now.
// Usage: npm run api:check   (needs backend/.venv; touches nothing in backend/)
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const frontend = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const backend = resolve(frontend, "..", "backend");
const python = process.platform === "win32"
  ? join(backend, ".venv", "Scripts", "python.exe")
  : join(backend, ".venv", "bin", "python");
const folder = mkdtempSync(join(tmpdir(), "cmam-openapi-"));
const fresh = join(folder, "openapi.json");
try {
  execFileSync(python, ["-B", join(frontend, "scripts", "export_openapi.py"), fresh], {
    cwd: backend,
    stdio: ["ignore", "inherit", "inherit"],
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
  });
  const committed = JSON.parse(readFileSync(join(frontend, "openapi.json"), "utf8"));
  const current = JSON.parse(readFileSync(fresh, "utf8"));
  if (JSON.stringify(committed) !== JSON.stringify(current)) {
    console.error("frontend/openapi.json is out of date. Export it again and run npm run api:types.");
    process.exit(1);
  }
  console.log("frontend/openapi.json matches the backend.");
} finally {
  rmSync(folder, { recursive: true, force: true });
}
