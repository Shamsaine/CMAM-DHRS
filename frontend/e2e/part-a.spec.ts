// Part A path on the real backend: home, registration with a duplicate review, admission,
// a visit, and the OTP record with its checks. Invented children only.
import { expect, test, type Page } from "@playwright/test";
import { SITE_NAMES, chooseWorkingSite, daysAgo, shot, signIn } from "./helpers";

const ADMITTED = daysAgo(14);
const VISITED = daysAgo(7);

/** A date as the app shows it, for example "24 Dec 2026". */
function shown(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

async function nextStep(page: Page, phone: boolean) {
  if (phone) await page.getByRole("button", { name: "Next", exact: true }).click();
}

test("register a child after a duplicate review, admit, record a visit and read the checks", async ({ page }, info) => {
  const phone = info.project.name === "phone";

  await signIn(page);
  await chooseWorkingSite(page, SITE_NAMES.facility);
  await expect(page.getByRole("heading", { name: "Children in OTP" })).toBeVisible();
  await expect(page.getByRole("main").getByText("Loading…")).toHaveCount(0);
  await shot(page, info, "1-home");

  // Registration: the same details as a child already registered.
  await page.getByRole("link", { name: "Register a child" }).first().click();
  await page.getByLabel(/^First name/).fill("Amina");
  await page.getByLabel(/^Last name \(surname\)/).fill("Bello");
  await page.getByLabel(/^Sex/).selectOption({ label: "Female" });
  await page.getByLabel(/^Date of birth/).fill("2025-03-14");
  await page.getByRole("button", { name: "Register the child" }).click();
  await expect(page.getByRole("heading", { name: "Is this a child who is already registered?" })).toBeVisible();
  await expect(page.getByText("Same date of birth").first()).toBeVisible();
  await shot(page, info, "2-registration-duplicate");

  await page.getByRole("button", { name: "This is a different child" }).first().click();
  await page.getByLabel("I have compared the details and this is a different child.").check();
  await page.getByRole("button", { name: "Register as a different child" }).click();
  await expect(page.getByRole("heading", { name: "The child is registered" })).toBeVisible();
  await page.getByRole("link", { name: "Admit to OTP" }).click();

  // Admission (four steps on a phone, one page on larger screens).
  await expect(page.getByRole("heading", { name: "OTP admission" })).toBeVisible();
  await page.getByLabel(/^OTP site/).selectOption({ label: SITE_NAMES.facility });
  await page.getByLabel(/^Date of admission/).fill(ADMITTED);
  await page.getByLabel(/^Age/).fill("14");
  await page.getByLabel(/^Referral source/).selectOption({ label: "Community" });
  await nextStep(page, phone);
  await page.getByLabel(/^Entry category/).selectOption({ label: "New case" });
  await page.getByLabel(/^Entry sub-type/).selectOption({ label: "New admission" });
  await nextStep(page, phone);
  await page.getByLabel(/^Weight \(kg\)/).fill("6.4");
  await page.getByLabel(/^Height or length/).fill("71.5");
  await page.getByRole("textbox", { name: /^MUAC/ }).fill("108");
  await page.getByLabel(/^Bilateral pitting oedema/).first().selectOption({ label: "No oedema" });
  await page.getByRole("checkbox", { name: "MUAC" }).check();
  await expect(page.getByText("Looking up the table…")).toHaveCount(0);
  await nextStep(page, phone);
  await shot(page, info, "3-admission");
  await page.getByRole("button", { name: "Save the admission" }).click();
  await expect(page.getByRole("heading", { name: "The admission is saved" })).toBeVisible();
  await page.getByRole("link", { name: "Open the OTP record" }).click();
  await expect(page.getByRole("heading", { name: "Checks against the national guideline" })).toBeVisible();

  // A visit with a lower weight.
  await page.getByRole("link", { name: "Record visit" }).first().click();
  await expect(page.getByRole("heading", { name: "New visit" })).toBeVisible();
  await page.getByLabel(/^Date of visit/).fill(VISITED);
  await page.getByLabel(/^Weight \(kg\)/).fill("6.2");
  await page.getByRole("textbox", { name: /^MUAC/ }).fill("110");
  await expect(page.getByText("-0.2")).toBeVisible();
  await page.getByLabel(/^Appetite test/).selectOption({ label: "Good" });
  await page.getByLabel(/^Name of examiner/).fill("Nurse Test");
  await expect(page.getByText("Looking up the table…")).toHaveCount(0);
  await shot(page, info, "5-visit");
  await page.getByRole("button", { name: "Save the visit" }).click();

  // Back on the OTP record, with the checks reloaded.
  await expect(page.getByText("The visit is saved")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Checks against the national guideline" })).toBeVisible();
  await expect(page.getByText("The checks could not be loaded")).toHaveCount(0);
  // The record opens with the new values, not the ones from before the save.
  await expect(page.getByText(`Last attended on ${shown(VISITED)}.`)).toBeVisible({ timeout: 1_000 });
  await shot(page, info, "4-otp-record-with-checks");

  // After sign-out, the back button shows no child.
  if (phone) await page.getByRole("button", { name: "More" }).click();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Sign in to CMAM-DHRS" })).toBeVisible();
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Sign in to CMAM-DHRS" })).toBeVisible();
  await expect(page.getByText("Amina")).toHaveCount(0);
});
