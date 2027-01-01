/// <reference lib="dom" />
// Part B journeys on the real backend. Invented children only. The journeys run on the desktop
// size; the accessibility sweep runs on phone and desktop. Every test signs in itself.
import { expect, test, type Page, type Request, type TestInfo } from "@playwright/test";
import { SITE_NAMES, apiSession, chooseWorkingSite, daysAgo, expectAccessible, seedOtpChild, shot, signIn } from "./helpers";
import { API_ORIGIN, WEB_ORIGIN } from "./stack";

const journeysOnly = (info: TestInfo) => test.skip(info.project.name !== "desktop", "Journeys run on the desktop size.");

/** Watches every request and console line of the page, for the privacy checks at the end. */
function watch(page: Page) {
  const requests: Request[] = [];
  const consoleLines: string[] = [];
  page.on("request", (request) => requests.push(request));
  page.on("console", (message) => consoleLines.push(message.text()));
  return { requests, consoleLines };
}

/** Nothing about a child on the device, in a URL, the title or the console; no other host. */
async function expectPrivate(page: Page, seen: ReturnType<typeof watch>, names: string[]) {
  const storage = await page.evaluate(async () => ({
    local: Object.keys(localStorage).map((key) => [key, localStorage.getItem(key) ?? ""]),
    session: sessionStorage.length,
    databases: "databases" in indexedDB ? (await indexedDB.databases()).length : 0,
    caches: "caches" in window ? (await caches.keys()).length : 0,
    title: document.title,
  }));
  expect(storage.session, "sessionStorage").toBe(0);
  expect(storage.databases, "IndexedDB").toBe(0);
  expect(storage.caches, "Cache Storage").toBe(0);
  for (const [key] of storage.local) expect(key, "only device keys in localStorage").toMatch(/^cmam\./);
  const everything = [storage.title, ...storage.local.flat(), ...seen.requests.map((request) => request.url()), ...seen.consoleLines].join("\n");
  for (const name of names) expect(everything.includes(name), `${name} on the device, in a URL, the title or the console`).toBe(false);
  const hosts = new Set(seen.requests.map((request) => new URL(request.url()).origin));
  for (const host of hosts) expect([WEB_ORIGIN, API_ORIGIN, "null"]).toContain(host === "data:" ? "null" : host);
}

async function signedIn(page: Page) {
  await signIn(page);
  await chooseWorkingSite(page, SITE_NAMES.facility);
}

test("three visits, the checks, the assessment, a medicine and a recovered exit", async ({ page, request }, info) => {
  journeysOnly(info);
  const api = await apiSession(request);
  const child = { first_name: "Fatima", last_name: "Recoverytest" };
  const { admissionId } = await seedOtpChild(api, child, { admittedDaysAgo: 35, visitsDaysAgo: [28, 21, 14] });
  const seen = watch(page);

  await signedIn(page);
  await page.goto(`/app/otp/${admissionId}`);
  await expect(page.getByRole("heading", { name: "Checks against the national guideline" })).toBeVisible();
  await expect(page.getByText("The checks could not be loaded")).toHaveCount(0);

  // Assessment, with the "no HIV here" note under free text.
  await page.getByRole("link", { name: "Assessment", exact: true }).click();
  await expect(page.getByText("No admission assessment has been recorded yet.")).toBeVisible();
  await page.getByRole("button", { name: "Record the assessment" }).click();
  await page.getByLabel(/^Problems reported by the caregiver/).fill("Poor appetite for two days");
  await expect(page.getByText("Do not write HIV information here.").first()).toBeVisible();
  await page.getByRole("button", { name: "Save assessment" }).click();
  await expect(page.getByText("Poor appetite for two days")).toBeVisible();

  // A medicine.
  await page.goto(`/app/otp/${admissionId}/treatments/new`);
  await page.getByLabel(/^Medicine/).selectOption({ label: "Amoxicillin" });
  await page.getByRole("button", { name: "Save medicine" }).click();
  await expect(page.getByRole("heading", { name: "Medicines", level: 1 })).toBeVisible();
  await expect(page.getByText("Amoxicillin").first()).toBeVisible();

  // Exit as recovered: nothing is chosen for the user; a summary before saving.
  await page.goto(`/app/otp/${admissionId}/exit`);
  for (const radio of await page.getByRole("radio").all()) await expect(radio).not.toBeChecked();
  await page.getByRole("radio", { name: /^Recovered/ }).check();
  await page.getByLabel(/^Exit date/).fill(daysAgo(7));
  await page.getByRole("button", { name: "Review the exit" }).click();
  const summary = page.getByRole("dialog", { name: "Before you save the exit" });
  await expect(summary.getByText("OTP care for this admission ends.")).toBeVisible();
  await summary.getByRole("button", { name: "Save the exit" }).click();
  await expect(page.getByText("The exit was saved.")).toBeVisible();
  await expect(page.getByText("The episode was closed by this exit.").or(page.getByText("The episode is still open."))).toBeVisible();
  await shot(page, info, "b1-exit-recovered");

  await expectPrivate(page, seen, [child.first_name, child.last_name]);
});

test("transfer to stabilisation care, arrival, return to OTP and receive", async ({ page, request }, info) => {
  journeysOnly(info);
  const api = await apiSession(request);
  const child = { first_name: "Maryam", last_name: "Transfertest" };
  const { admissionId } = await seedOtpChild(api, child, { admittedDaysAgo: 20, visitsDaysAgo: [13] });

  await signedIn(page);
  await page.goto(`/app/otp/${admissionId}/transfers/new`);
  await page.getByRole("radio", { name: /To inpatient care/ }).check();
  await page.getByLabel(/^Transfer date/).fill(daysAgo(6));
  await page.getByRole("radio", { name: "A site not in the system" }).check();
  await page.getByLabel(/^Name of the destination/).fill("Invented Stabilisation Centre");
  await page.getByRole("checkbox", { name: "Acutely Ill" }).check();
  await page.getByRole("button", { name: "Review the transfer" }).click();
  const summary = page.getByRole("dialog", { name: "Before you save the transfer" });
  await expect(summary.getByText(/^OTP care ends on/)).toBeVisible();
  await summary.getByRole("button", { name: "Save the transfer" }).click();

  // The slip: record the arrival.
  await expect(page.getByRole("heading", { name: "Transfer slip" })).toBeVisible();
  await expect(page.getByText("Pending", { exact: true }).first()).toBeVisible();
  await shot(page, info, "b2-transfer-slip");
  await page.getByRole("button", { name: "Record arrival" }).click();
  const arrival = page.getByRole("dialog", { name: "Record arrival" });
  await arrival.getByLabel(/^Date arrived/).fill(daysAgo(5));
  await arrival.getByRole("button", { name: "Save arrival" }).click();
  await expect(page.getByText("Arrived", { exact: true }).first()).toBeVisible();

  // Back to OTP at a registered site, then receive.
  await page.getByRole("link", { name: "Record return to OTP" }).click();
  await page.getByLabel(/^Transfer date/).fill(daysAgo(2));
  await page.getByRole("radio", { name: "A registered site" }).check();
  await page.getByLabel(/^Destination site/).selectOption({ label: SITE_NAMES.facility });
  await page.getByRole("checkbox", { name: "Good appetite" }).check();
  await page.getByRole("button", { name: "Save the return" }).click();
  await expect(page.getByRole("heading", { name: "Transfer slip" })).toBeVisible();
  await page.getByRole("link", { name: "Receive the child" }).click();
  await expect(page.getByRole("heading", { name: "Receive a transferred child" })).toBeVisible();
  await expect(page.getByText("The type of entry is filled in by the server from the transfer.")).toBeVisible();
  await page.getByLabel(/^Date of admission/).fill(daysAgo(1));
  await page.getByRole("textbox", { name: /^MUAC/ }).fill("114");
  await page.getByRole("button", { name: "Save the admission" }).click();
  await expect(page.getByRole("heading", { name: "Checks against the national guideline" })).toBeVisible();
  await expect(page.getByText(child.first_name).first()).toBeVisible();

  // The transfers list shows the arrived referral.
  await page.goto("/app/transfers");
  await page.getByRole("tab", { name: "All" }).click();
  await expect(page.getByText(`${child.first_name}`).first()).toBeVisible();
});

test("absences, a home visit, a defaulter exit, confirmation and a linked readmission", async ({ page, request }, info) => {
  journeysOnly(info);
  const api = await apiSession(request);
  const child = { first_name: "Khadija", last_name: "Defaultertest" };
  const { admissionId, patientId } = await seedOtpChild(api, child, { admittedDaysAgo: 40, visitsDaysAgo: [33] });

  await signedIn(page);
  await page.goto(`/app/otp/${admissionId}`);
  for (const days of [26, 19, 12]) {
    await page.getByRole("button", { name: "Record absence" }).click();
    const dialog = page.getByRole("dialog", { name: "Record absence" });
    await dialog.getByLabel(/^Date of the missed session/).fill(daysAgo(days));
    await dialog.getByRole("button", { name: "Save the absence" }).click();
    await expect(page.getByText("The absence is saved.")).toBeVisible();
  }

  // Follow-up list: the child is there; no number is filled in for the user.
  await page.goto("/app/follow-up");
  await expect(page.getByLabel(/^At least this many missed visits/)).toHaveValue("");
  await expect(page.getByText(child.first_name).first()).toBeVisible();

  // Request a home visit, then record what was found.
  await page.goto(`/app/otp/${admissionId}/home-visits/new`);
  await page.getByRole("radio", { name: "A request for a home visit" }).check();
  await page.getByLabel(/^Date requested/).fill(daysAgo(11));
  await page.getByRole("checkbox", { name: "Absenteeism" }).check();
  await page.getByRole("button", { name: "Save the request" }).click();
  await expect(page.getByRole("heading", { name: "Home visit" })).toBeVisible();
  await page.getByRole("button", { name: "Record the result" }).click();
  const result = page.getByRole("dialog", { name: "Record the result of the visit" });
  await result.getByLabel(/^Date of the visit/).fill(daysAgo(10));
  await result.getByLabel(/^Visited by/).fill("Community volunteer Test");
  await result.getByRole("radio", { name: "Alive" }).check();
  await result.getByRole("button", { name: "Save the result" }).click();
  await expect(page.getByText(/^Completed/).first()).toBeVisible();

  // Defaulter exit.
  await page.goto(`/app/otp/${admissionId}/exit`);
  await page.getByRole("radio", { name: /^Defaulter/ }).check();
  await page.getByLabel(/^Exit date/).fill(daysAgo(9));
  await page.getByLabel(/^Reason for default, as recorded/).fill("Family travelled");
  await page.getByRole("button", { name: "Review the exit" }).click();
  await page.getByRole("dialog", { name: "Before you save the exit" }).getByRole("button", { name: "Save the exit" }).click();
  await expect(page.getByText("The exit was saved.")).toBeVisible();

  // Defaulters list: record that the child is alive.
  await page.goto("/app/defaulters");
  const row = page.getByRole("listitem").filter({ hasText: child.first_name });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: "Record known alive" }).click();
  const confirm = page.getByRole("dialog", { name: "Record that the child is alive" });
  await confirm.getByLabel(/^Date the child was known to be alive/).fill(daysAgo(3));
  await confirm.getByRole("button", { name: "Save the date" }).click();
  await expect(page.getByText("The date was saved.")).toBeVisible();
  await shot(page, info, "b3-defaulters");

  // Readmission linked to the earlier admission.
  await page.goto(`/app/patients/${patientId}`);
  await page.getByRole("link", { name: "Admit to OTP" }).click();
  await expect(page.getByRole("heading", { name: "OTP admission" })).toBeVisible();
  await page.getByLabel(/^OTP site/).selectOption({ label: SITE_NAMES.facility });
  await page.getByLabel(/^Date of admission/).fill(daysAgo(1));
  await page.getByLabel(/^Entry category/).selectOption({ label: "New case" });
  await page.getByLabel(/^Entry sub-type/).selectOption({ label: "New admission" });
  await page.getByRole("textbox", { name: /^MUAC/ }).fill("110");
  await page.getByRole("checkbox", { name: "MUAC" }).check();
  await page.getByLabel("Link this admission to the earlier one").check();
  await page.getByRole("button", { name: "Save the admission" }).click();
  await expect(page.getByRole("heading", { name: "The admission is saved" })).toBeVisible();
});

test("a double tap saves once, and a conflict is reviewed field by field", async ({ page, request }, info) => {
  journeysOnly(info);
  const api = await apiSession(request);
  const { admissionId, visits } = await seedOtpChild(api, { first_name: "Zuwaira", last_name: "Conflicttest" }, { admittedDaysAgo: 15, visitsDaysAgo: [8] });

  await signedIn(page);
  // Double tap on save.
  await page.goto(`/app/otp/${admissionId}/treatments/new`);
  await page.getByLabel(/^Medicine/).selectOption({ label: "Vitamin A" });
  const posts: string[] = [];
  page.on("request", (sent) => {
    if (sent.method() === "POST" && sent.url().includes("/treatments")) posts.push(sent.url());
  });
  await page.getByRole("button", { name: "Save medicine" }).dblclick();
  await expect(page.getByRole("heading", { name: "Medicines", level: 1 })).toBeVisible();
  expect(posts).toHaveLength(1);
  const saved = await api.get<{ items: unknown[] }>(`/otp/admissions/${admissionId}/treatments?page_size=100`);
  expect(saved.items).toHaveLength(1);

  // Conflict: someone else corrects the visit while the form is open.
  const visit = visits[0]!;
  await page.goto(`/app/otp/${admissionId}/visits/${visit.id}/correct`);
  await page.getByLabel(/^Name of examiner/).fill("Nurse Mine");
  await api.patch(`/otp/visits/${visit.id}`, { examiner_name: "Nurse Theirs", expected_updated_at: visit.updated_at });
  await page.getByRole("button", { name: "Save correction" }).click();
  const review = page.getByRole("dialog", { name: "Someone else saved this record first" });
  await expect(review.getByText("Nurse Theirs")).toBeVisible();
  await expect(review.getByRole("button", { name: "Save my choices" })).toBeDisabled();
  await expectAccessible(page, "conflict review");
  await review.getByRole("radio", { name: /Your value/ }).check();
  await review.getByRole("button", { name: "Save my choices" }).click();
  await expect(page.getByRole("heading", { name: "Visit" })).toBeVisible();
  await expect(page.getByText("Nurse Mine")).toBeVisible();
});

test("every Part B page passes the accessibility check", async ({ page, request }, info) => {
  test.skip(info.project.name === "tablet", "Checked at phone and desktop sizes.");
  // About 25 pages, each loaded and scanned: more than the usual two minutes on the demo laptop.
  test.setTimeout(600_000);
  const api = await apiSession(request);
  const seed = await seedOtpChild(api, { first_name: "Rukayya", last_name: `Axe${info.project.name}` }, { admittedDaysAgo: 30, visitsDaysAgo: [23, 16] });
  const homeVisit = await api.post<{ id: string }>(`/otp/admissions/${seed.admissionId}/home-visits`, { requested_on: daysAgo(2), reason_codes: ["absenteeism"] });
  const other = await seedOtpChild(api, { first_name: "Hauwa", last_name: `Slip${info.project.name}` }, { admittedDaysAgo: 20 });
  const slip = await api.post<{ id: string }>(`/otp/admissions/${other.admissionId}/transfers`, {
    to_component_code: "inpatient_care",
    transfer_date: daysAgo(1),
    destination_name_as_recorded: "Invented Stabilisation Centre",
    reason_codes: ["anorexia"],
  });

  await signedIn(page);
  const pages: [string, string][] = [
    [`/app/otp/${seed.admissionId}`, "Checks against the national guideline"],
    [`/app/otp/${seed.admissionId}/correct`, "Correct the admission"],
    [`/app/otp/${seed.admissionId}/visits/${seed.visits[0]!.id}`, "Visit"],
    [`/app/otp/${seed.admissionId}/visits/${seed.visits[0]!.id}/correct`, "Correct the visit"],
    [`/app/otp/${seed.admissionId}/assessment`, "Admission assessment"],
    [`/app/otp/${seed.admissionId}/treatments`, "Medicines"],
    [`/app/otp/${seed.admissionId}/treatments/new`, "Record a medicine"],
    [`/app/otp/${seed.admissionId}/home-visits`, "Home visits"],
    [`/app/home-visits/${homeVisit.id}`, "Home visit"],
    [`/app/otp/${seed.admissionId}/transfers`, "Transfers"],
    [`/app/otp/${seed.admissionId}/transfers/new`, "Record a transfer"],
    [`/app/otp/${seed.admissionId}/exit`, "Exit"],
    [`/app/transfers/${slip.id}`, "Transfer slip"],
    [`/app/transfers/${slip.id}/correct`, "Correct the transfer"],
    ["/app/transfers", "Transfers"],
    ["/app/follow-up", "Follow-up"],
    ["/app/defaulters", "Defaulters"],
    [`/app/patients/${seed.patientId}`, "Child record"],
    [`/app/patients/${seed.patientId}/edit`, "Edit the child's details"],
    ["/app/profile", "Account"],
    ["/app/in-development", "Features in development"],
  ];
  for (const [path, heading] of pages) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading, exact: true }).first()).toBeVisible();
    await expect(page.getByRole("main").getByText("Loading…")).toHaveCount(0);
    await expectAccessible(page, `${info.project.name} ${path}`);
  }
  // The new-transfer form with a kind chosen, and the exit form with a category chosen.
  await page.goto(`/app/otp/${seed.admissionId}/transfers/new`);
  await page.getByRole("radio", { name: /To inpatient care/ }).check();
  await expectAccessible(page, `${info.project.name} transfer form`);
  await page.goto(`/app/otp/${seed.admissionId}/exit`);
  await page.getByRole("radio", { name: /^Defaulter/ }).check();
  await expectAccessible(page, `${info.project.name} exit form`);
  await shot(page, info, "b4-exit-form");
});

/** Presses Tab until the focused element has this accessible name (by label). */
async function tabTo(page: Page, name: RegExp, limit = 80) {
  for (let i = 0; i < limit; i += 1) {
    await page.keyboard.press("Tab");
    const label = await page.evaluate(() => {
      const element = document.activeElement as HTMLElement | null;
      if (!element) return "";
      const id = element.id;
      const byFor = id ? document.querySelector(`label[for="${CSS.escape(id)}"]`)?.textContent : null;
      return (byFor ?? element.closest("label")?.textContent ?? element.getAttribute("aria-label") ?? element.textContent ?? "").trim();
    });
    if (name.test(label)) return;
  }
  throw new Error(`Tab never reached ${name}`);
}

/** Moves through a focused drop-down with the arrow keys until this option is chosen. */
async function arrowTo(page: Page, option: string, limit = 40) {
  // The options of some drop-downs (sites, reference lists) arrive from the server after the page.
  await expect
    .poll(() =>
      page.evaluate((wanted) => {
        const element = document.activeElement;
        return element instanceof HTMLSelectElement && Array.from(element.options).some((item) => item.textContent?.trim() === wanted);
      }, option),
    )
    .toBe(true);
  for (let i = 0; i < limit; i += 1) {
    const chosen = await page.evaluate(() => {
      const element = document.activeElement;
      return element instanceof HTMLSelectElement ? (element.selectedOptions[0]?.textContent ?? "").trim() : null;
    });
    if (chosen === null) throw new Error("The focused element is not a drop-down.");
    if (chosen === option) return;
    await page.keyboard.press("ArrowDown");
  }
  throw new Error(`The drop-down never reached ${option}`);
}

test("registration, admission and a visit with the keyboard only", async ({ page }, info) => {
  journeysOnly(info);
  await signedIn(page);
  await page.goto("/app/patients/new");
  await expect(page.getByRole("heading", { name: "Register a child" })).toBeVisible();
  await tabTo(page, /^Site of registration/);
  await arrowTo(page, SITE_NAMES.facility);
  await tabTo(page, /^First name/);
  await page.keyboard.type("Safiya");
  await tabTo(page, /^Last name \(surname\)/);
  await page.keyboard.type("Keyboardtest");
  await tabTo(page, /^Register the child$/);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "The child is registered" })).toBeVisible();
  await tabTo(page, /^Admit to OTP$/);
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { name: "OTP admission" })).toBeVisible();
  await tabTo(page, /^OTP site/);
  await arrowTo(page, SITE_NAMES.facility);
  await tabTo(page, /^Entry category/);
  await arrowTo(page, "New case");
  await tabTo(page, /^Entry sub-type/);
  await arrowTo(page, "New admission");
  await tabTo(page, /^MUAC/);
  await page.keyboard.type("109");
  await tabTo(page, /^MUAC$/);
  await page.keyboard.press("Space");
  await tabTo(page, /^Save the admission$/);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "The admission is saved" })).toBeVisible();
  await tabTo(page, /^Open the OTP record$/);
  await page.keyboard.press("Enter");

  await expect(page.getByRole("heading", { name: "Checks against the national guideline" })).toBeVisible();
  await tabTo(page, /^Record visit$/);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "New visit" })).toBeVisible();
  await tabTo(page, /^MUAC/);
  await page.keyboard.type("111");
  await tabTo(page, /^Appetite test/);
  await arrowTo(page, "Good");
  await tabTo(page, /^Save the visit$/);
  await page.keyboard.press("Enter");
  await expect(page.getByText("The visit is saved")).toBeVisible();
});
