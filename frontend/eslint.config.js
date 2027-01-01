import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "node_modules", "src/api/schema.d.ts", "playwright-report", "test-results"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommended],
    languageOptions: { ecmaVersion: 2022, globals: { ...globals.browser, ...globals.node } },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // Patient data must never reach the console (Stage 19 privacy rule).
      "no-console": "error",
    },
  },
  {
    files: ["src/**/*.{ts,tsx}"],
    rules: {
      "no-restricted-globals": [
        "error",
        { name: "localStorage", message: "Use src/lib/device.ts; only the site id may be kept." },
        { name: "sessionStorage", message: "No browser storage for app data." },
        { name: "indexedDB", message: "No browser storage for app data." },
        { name: "caches", message: "No browser storage for app data." },
      ],
      "no-restricted-properties": [
        "error",
        ...["window", "globalThis", "self"].flatMap((object) =>
          ["localStorage", "sessionStorage", "indexedDB", "caches"].map((property) => ({
            object,
            property,
            message: "No browser storage for app data (only src/lib/device.ts keeps the site id).",
          })),
        ),
        { object: "navigator", property: "serviceWorker", message: "No service worker in this stage (P55)." },
      ],
    },
  },
);
