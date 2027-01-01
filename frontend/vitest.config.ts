import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// On Windows, Git Bash starts Node in "c:\\..." while Vitest resolves its own files as "C:\\...".
// Vitest is then loaded twice and every file fails with "Vitest failed to find the runner".
// Changing directory here is too late, so say what to do instead. PowerShell is not affected.
if (/^[a-z]:\\/.test(process.cwd())) {
  throw new Error("Run the tests from PowerShell (or a shell that keeps the drive letter in capitals).");
}

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    restoreMocks: true,
    // Generous time per test, as for the browser tests: the demo laptop is slow under the full suite.
    testTimeout: 15_000,
  },
});
