/* global process, console */
// Prepares a fresh development stack for the journeys (README.md, « Préalables »): each of the two
// accounts signs in once, which creates its application account, then both join the main
// organisation (author with the `author` role). Development stacks only; fictitious data.
import { execFileSync } from "node:child_process";

import { chromium } from "@playwright/test";

const baseURL = process.env.E2E_BASE_URL ?? "https://app.kimoko.localhost";
const password = process.env.E2E_PASSWORD ?? "kimoko-dev-password";
const author = process.env.E2E_AUTHOR ?? "author@dev.local";
const member = process.env.E2E_MEMBER ?? "guest@dev.local";
const container = process.env.E2E_DB_CONTAINER ?? "kimoko-database";
const org = process.env.E2E_ORG_SLUG ?? "plateforme";

async function firstSignIn(browser, email) {
  const context = await browser.newContext({
    baseURL,
    ignoreHTTPSErrors: true,
    locale: "fr-FR",
  });
  const page = await context.newPage();
  await page.goto("/");
  await page.getByRole("button", { name: "Se connecter" }).click();
  await page.locator("#username").fill(email);
  await page.locator("#password").fill(password);
  await page.locator("#kc-login").click();
  await page.getByRole("button", { name: "Se déconnecter" }).waitFor({ timeout: 60_000 });
  await context.close();
}

// Emails come from the environment of a development stack: refuse anything but a plain address.
const plain = /^[\w.+-]+@[\w.-]+$/;
for (const email of [author, member]) {
  if (!plain.test(email)) throw new Error("Invalid account address.");
}
if (!/^[a-z0-9-]+$/.test(org)) throw new Error("Invalid organisation slug.");

const sql = (query) =>
  execFileSync("docker", [
    "exec",
    "-u",
    "postgres",
    container,
    "psql",
    "-U",
    "postgres",
    "-d",
    "kimoko_private",
    "-At",
    "-v",
    "ON_ERROR_STOP=1",
    "-c",
    query,
  ]).toString();

const browser = await chromium.launch({
  ...(process.env.E2E_CHANNEL && { channel: process.env.E2E_CHANNEL }),
  ...(process.env.E2E_HOST_RULES && {
    args: [`--host-resolver-rules=${process.env.E2E_HOST_RULES}`],
  }),
});
try {
  await firstSignIn(browser, author);
  await firstSignIn(browser, member);
} finally {
  await browser.close();
}

for (const [email, role] of [
  [author, "author"],
  [member, null],
]) {
  sql(
    `insert into app.membership (id, organization_id, user_id)
     select gen_random_uuid(), o.id, u.id from app.organization o, app.app_user u
     where o.slug = '${org}' and u.email = '${email}' on conflict do nothing`,
  );
  if (role !== null) {
    sql(
      `insert into app.membership_role (membership_id, organization_id, role_code)
       select m.id, m.organization_id, '${role}' from app.membership m
       join app.app_user u on u.id = m.user_id join app.organization o on o.id = m.organization_id
       where u.email = '${email}' and o.slug = '${org}' on conflict do nothing`,
    );
  }
}
console.log(`Members ready: ${author} (author), ${member}.`);
