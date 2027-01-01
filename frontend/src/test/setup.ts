import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { resetSessionForTests } from "../api/session";
import { server } from "./server";

// The demo laptop also runs other projects: under the full suite, finding an element can take
// longer than Testing Library's default of one second. What is checked does not change.
configure({ asyncUtilTimeout: 3_000 });

// MSW 3: a request no handler answers fails the test.
beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
  resetSessionForTests();
});
afterAll(() => server.close());
