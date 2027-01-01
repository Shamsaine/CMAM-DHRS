# CMAM-DHRS front end (OTP demo)

A web app for the outpatient therapeutic programme (OTP), built for a stakeholder demo. It works
on a phone, a tablet or a computer. The administrator is the only role, and the app works only
online. The backend decides every rule. The app shows what the backend returns and computes no
clinical threshold, classification or dose itself.

Screens and their API calls are listed in [design/screens.md](design/screens.md). Open decisions
are P47–P60 and O60–O69 in the [decision register](decisions/clinical-decision-register.md).

## Running it (Windows, PowerShell)

You need Docker Desktop and Node.js 22.22.2 or later (`node --version`).

1. Start the backend. It is served at `http://127.0.0.1:8001`:

   ```powershell
   cd C:\Users\USER\Desktop\MyProjects\CMAM-DHRS\backend
   docker compose up -d
   docker compose ps
   ```

2. Install the front end once, and again whenever `package-lock.json` changes:

   ```powershell
   cd C:\Users\USER\Desktop\MyProjects\CMAM-DHRS\frontend
   npm ci
   ```

3. Start the front end:

   ```powershell
   npm run dev
   ```

4. Open **http://localhost:5173**. Always use `localhost` in the browser, not `127.0.0.1`. The
   sign-in cookie is only sent to the same site, and the development server passes `/api` on to
   the backend.

To use a different backend address or port, copy `.env.example` to `.env` and change
`API_PROXY_TARGET` or `PORT`. Any port you use must be listed in the backend's `CORS_ORIGINS`.

### The first administrator

An empty database has no account. Two console scripts in `backend/scripts` create the first one,
and you run them yourself. The first script asks for a password in the terminal and does not show
it while you type. Never put a password in a command line, a file or a message.

```powershell
cd C:\Users\USER\Desktop\MyProjects\CMAM-DHRS\backend
docker compose exec api python scripts/create_bootstrap_account.py --email you@example.org
docker compose exec api python scripts/bootstrap_system_admin.py --email you@example.org --first-name "Given" --last-name "Family"
```

Then sign in at http://localhost:5173 with that email and password.

### First steps in an empty database

1. Open **Sites**. Add a state, then an LGA inside it, a ward inside the LGA, and a facility
   inside the ward. The server decides which levels may sit under which.
2. Choose the facility under **Working at** at the top of the page. The device keeps only this
   choice and no patient data.
3. On **Home**, choose **Register a child** and register an invented child. Then admit the child
   to OTP and record a visit.

### Trying it on a real phone

Use USB port forwarding from Chrome, so that the phone also opens `localhost`:

1. On the phone, turn on developer options and USB debugging, then connect it by USB.
2. On the computer, open `chrome://inspect/#devices` in Chrome and choose **Port forwarding**.
   Add `5173` → `localhost:5173` and tick **Enable port forwarding**.
3. In Chrome on the phone, open `http://localhost:5173`.

Opening the app over the local network by IP address (for example `http://192.168.1.20:5173`)
does not work. The backend refuses that origin unless `CORS_ORIGINS` is changed. The page would
also not be a secure context, so the browser would not offer Web Locks, which keep the session
in step across tabs.

### Features in development

The **Features in development** page (in the account menu) lists what is planned but not part of
the demo: offline use, other staff roles, RUTF stock, the monthly report and dashboard, inpatient
care, SFP and other languages. It gives no dates and makes no promises.

### Production build

`npm run build` type-checks the code and writes `dist/`, with a Content-Security-Policy that
allows only the same origin. Hosting is not part of this stage.

## Commands

| Command | What it does |
| --- | --- |
| `npm run dev` | Development server on http://localhost:5173 |
| `npm run build` | Type-check and production build |
| `npm run typecheck` / `npm run lint` | TypeScript and ESLint |
| `npm test` | Unit, session and component tests (Vitest, jsdom, MSW) |
| `npm run e2e` | Browser tests on the isolated `_e2e` stack (see below) |
| `npm run api:types` | Regenerate `src/api/schema.d.ts` from `openapi.json` |
| `npm run api:check` | Check that `openapi.json` still matches the backend |

Run the tests from **PowerShell**. Git Bash starts Node with a lower-case drive letter (`c:\`),
which makes Vitest load twice and fail every file. `vitest.config.ts` stops early with a clear
message when that happens.

To refresh the API types after a backend change:

```powershell
cd C:\Users\USER\Desktop\MyProjects\CMAM-DHRS\frontend
..\backend\.venv\Scripts\python -B scripts\export_openapi.py
npm run api:types
```

### Browser tests

`npm run e2e` runs Playwright against the real backend on a separate stack:

- its own database `cmam_dhrs_e2e` on the **test** PostgreSQL server (port 55433), dropped and
  recreated on every run. The set-up refuses any database name that does not end in `_e2e`;
- Redis database 7 on the test Redis server (the backend tests use database 0);
- the API on port 8011 and the web app on port 5183, with raised login limits and
  `CORS_ORIGINS` for this stack only;
- a test administrator made by `e2e/bootstrap_e2e_admin.py`. That script is for tests only and
  calls the same services as the console scripts. Its generated password is kept in memory;
- every test signs in itself, and no saved login state is shared;
- screenshots go to `e2e/screenshots/<size>/`, which Git ignores;
- the test web server uses its own Vite cache (`node_modules/.vite-e2e`, set by `VITE_CACHE_DIR`),
  so it can run while your own `npm run dev` is open.

The Part A journey runs on phone, tablet and desktop. The Part B journeys run on the desktop size,
and the Part B accessibility sweep on phone and desktop. The waits are generous (30 s per check,
2 minutes per test, 10 minutes for the accessibility sweep) because the demo laptop also runs
other projects. For the same reason the unit tests allow 15 s per test and 3 s for an element
to appear.

The test PostgreSQL and Redis containers must be running (`docker compose -f compose.test.yaml up -d`
in `backend`). Do not run the browser tests at the same time as the backend test suite, because
both use the same PostgreSQL server.

## Structure

```text
frontend/
  src/
    api/         one HTTP client, session, typed errors, query flattening, save states
    app/         App, router, layout and navigation, session gate, query client
    components/  buttons, fields, inputs, three-state fields, dialogs, messages, error summary
    features/    one folder per area: auth, sites, home, patients, otp, visits, warnings,
                 assessment, treatments, exits, home-visits, transfers, follow-up, defaulters,
                 profile, shared (fields, corrections), misc
    lib/         dates, decimals, MUAC, form conversion, corrections, one-save-at-a-time,
                 permissions, device choices
    text/en.ts   every visible word
    test/        test server, fixtures, render helpers, static checks
  e2e/           Playwright stack, seed and browser tests
```

Each feature folder has an `api.ts` with named functions such as `recordVisit`. Screens call
those functions and never the HTTP client.

## Session handling

- The access token lives in memory only. The refresh token is an HttpOnly cookie that the page
  cannot read.
- On start the app refreshes once. During work, a `401 AUTH_TOKEN_EXPIRED` refreshes once and
  repeats the request once. All callers share one refresh: one per tab, and one across tabs
  through Web Locks.
- A refused refresh (401) ends the session. Any other failure keeps the user signed in and offers
  **Try again**.
- When the session ends during work, a sign-in dialog opens over the page and the form is kept.
  The same account continues where it was. Another account clears everything and goes to Home.
- Saving disables **Save** while sending, ignores a second press and never repeats a save on its
  own. The second press is stopped in `src/lib/mutation.ts`, which every save uses (a static test
  checks this): the button's own state changes one render too late to stop a fast double tap. If the connection is lost during a save, the page says *"We could not confirm that this was
  saved"* and reloads the records, so you can check before saving again.
- Signing out clears the cache in every open tab. After signing out, the browser's back button
  shows no child.

## How to add a screen

1. Add the API functions to the feature's `api.ts`, using `api.GET/POST/PATCH(...)` and
   `unwrap()`. Paths include `/api/v1`.
2. Keep three steps separate: form values (`XValues` and `emptyX()`), conversion to the request
   (`toXCreate(values)`, a pure function with its own test), and sending (`useMutation` from
   `src/lib/mutation.ts`, never straight from TanStack Query).
3. Build the form from `Field`, the inputs, `TriStateField` and `SelectInput` with values from
   `useReferenceSet`. Show the button state with `SaveButton` and `saveState(mutation)`, and add
   `ErrorSummary`, `ServerError` and `UnsavedChanges`.
4. Put every visible word in `src/text/en.ts`.
5. Add the route in `src/app/router.tsx`. If the screen needs a permission, guard the navigation
   item with `can(...)`. The server still decides.
6. For a correction, use `useCorrection` and `ConflictReview` from `features/shared/correction.tsx`:
   it sends only the changed fields with `expected_updated_at` and handles version conflicts.
7. Add a component test with MSW. If the screen is part of a main path, add a browser test too.

## Privacy rules

- No patient data in `localStorage`, `sessionStorage`, IndexedDB, Cache Storage, a URL, the page
  title or the console. Record ids in a URL are allowed. The device keeps only the working site id
  (`src/lib/device.ts`). Lint rules and a static test enforce this.
- The app sends requests to the API on the same origin and to no other host. Everything is
  bundled: no CDN, web fonts or analytics.
- Errors that are shown or logged never contain form values.
- Under every free-text field that others can read: *"Do not write HIV information here."* HIV
  status is shown only in its own closed section, and only when the server says
  `hiv_status_visible`.
- Tests, screenshots and examples use invented children only.

## Limits (backend gaps)

- Which entry sub-types belong to which category is known only in server code. The app lists all
  sub-types and the server refuses a mismatch (`OTP_ENTRY_CATEGORY_MISMATCH`).
- `/transfers` has no site filter. Home loads every unresolved transfer and filters them in the
  browser.
- Patients cannot be searched by phone number (O63).
- Saves carry no idempotency key, so a save whose answer was lost cannot be safely repeated
  automatically.
- Name searches send the name in the request URL (`?q=`). It never appears in the address bar.
- Which fields belong to which exit category is known only in server code. The exit form shows
  the fields of the chosen category from a list in the app, and the server refuses the rest.
- The HIV-related medicine codes (`art`, `cotrimoxazole_prophylaxis`) are not marked as HIV in the
  reference data, so the app names them in one file (`features/treatments/hiv.ts`).
- When "Other" medicine needs a written name is a server rule; the app asks for the name with
  "Other" and the server decides.
- Which transfer reasons go with which movement is not in the reference data; the app shows the
  inpatient set for transfers to inpatient care and the outpatient set otherwise.
- Which home-visit fields may be set in each status is known only in server code.

## What offline needs first (from the backend)

Offline use comes after the demo. The front end keeps the way open: screens call feature
functions, form values, conversion and sending are separate, and save states are named in one
place (`src/api/saveState.ts`). Before building it, the backend needs:

1. an id or idempotency key created on the device, so that a visit sent twice is saved once;
2. a rule for conflicts when two devices change the same record;
3. a way to download the children of one site;
4. a limit on how long an offline sign-in lasts;
5. protection of the data on a lost device.
