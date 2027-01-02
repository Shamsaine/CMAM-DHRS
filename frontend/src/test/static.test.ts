// Static checks of the source: no clinical threshold, no forbidden words, no browser storage.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(import.meta.dirname, "..");

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return /\.(ts|tsx)$/.test(name) && !/\.test\.tsx?$/.test(name) && !name.endsWith(".d.ts") ? [path] : [];
  });
}

const source = files(SRC).map((path) => ({ path: relative(SRC, path).split(sep).join("/"), text: readFileSync(path, "utf8") }));
const featureCode = source.filter((file) => file.path.startsWith("features/") || file.path.startsWith("components/") || file.path.startsWith("lib/"));

describe("no clinical rule in the front end", () => {
  // Guideline limits that must come from the server, never from front-end code.
  const limits = [/\b115\b/, /\b125\b/, /\b38\.5\b/, /\b35\.5\b/, /\b35\s*g\s*\/\s*kg/i, /\b11\.5\b/, /\b12\.5\b/, /\b3\.5\s*kg/i, /\b39\b/, /\b-3\s*SD/i];
  it.each(limits.map((pattern) => [pattern.source, pattern]))("no %s in feature code", (_name, pattern) => {
    const hits = featureCode.filter((file) => (pattern as RegExp).test(file.text)).map((file) => file.path);
    expect(hits).toEqual([]);
  });

  it.each(["all clear", "ready for discharge", "cured", "no problems"])("never the words %s", (words) => {
    const hits = source.filter((file) => file.text.toLowerCase().includes(words)).map((file) => file.path);
    expect(hits).toEqual([]);
  });
});

describe("no patient data on the device", () => {
  it("only lib/device.ts touches localStorage", () => {
    const hits = source.filter((file) => /localStorage/.test(file.text) && file.path !== "lib/device.ts").map((file) => file.path);
    expect(hits).toEqual([]);
  });

  it.each(["sessionStorage", "indexedDB", "caches.open", "serviceWorker", "console."])("no %s", (api) => {
    const hits = source.filter((file) => file.text.includes(api)).map((file) => file.path);
    expect(hits).toEqual([]);
  });

  it("no request to another host", () => {
    const hits = source.filter((file) => /https?:\/\/(?!localhost)/.test(file.text.replace(/http:\/\/localhost:5173/g, ""))).map((file) => file.path);
    expect(hits).toEqual([]);
  });
});

describe("HIV information stays in its own section", () => {
  // The HIV field names and HIV medicine codes appear only in these two files.
  const allowed = ["features/assessment/HivSection.tsx", "features/treatments/hiv.ts"];
  const names = [/\bhiv_test_date\b/, /\bhiv_test_result/, /\bon_art\b/, /\bon_cotrimoxazole_prophylaxis\b/, /["']art["']/, /["']cotrimoxazole_prophylaxis["']/];
  it.each(names.map((pattern) => [pattern.source, pattern]))("%s only in the HIV files", (_name, pattern) => {
    const hits = featureCode.filter((file) => (pattern as RegExp).test(file.text) && !allowed.includes(file.path)).map((file) => file.path);
    expect(hits).toEqual([]);
  });
});

describe("one save at a time", () => {
  it("every save goes through lib/mutation.ts", () => {
    const direct = /import\s*\{[^}]*\buseMutation\b[^}]*\}\s*from\s*"@tanstack\/react-query"/;
    const hits = source.filter((file) => direct.test(file.text) && file.path !== "lib/mutation.ts").map((file) => file.path);
    expect(hits).toEqual([]);
  });
});

describe("the report screens never work out a number", () => {
  // Every count, percentage and total comes from the server (Stage 20). The report
  // screens may only show it. Strings and comments are removed first; moving between
  // pages of a list is the one sum allowed.
  const reports = source.filter((file) => file.path.startsWith("features/reports/"));
  const strip = (text: string) =>
    text
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/\/\/[^\n]*/g, "")
      .replace(/`(?:\\.|[^`\\])*`/g, '""')
      .replace(/"(?:\\.|[^"\\])*"/g, '""')
      .replace(/'(?:\\.|[^'\\])*'/g, '""')
      .replace(/\bpage [-+] 1\b/g, "page");
  const arithmetic = [/\s[-+*/%]\s/, /\bMath\./, /\.reduce\(/, /[-+*/]=/, /\+\+|--(?!>)/, /\bparseFloat\(/, /\.toFixed\(/];

  it("finds the report files", () => {
    expect(reports.length).toBeGreaterThanOrEqual(5);
  });

  it.each(arithmetic.map((pattern) => [pattern.source, pattern]))("no %s in features/reports", (_name, pattern) => {
    const hits = reports.filter((file) => (pattern as RegExp).test(strip(file.text))).map((file) => file.path);
    expect(hits).toEqual([]);
  });
});
