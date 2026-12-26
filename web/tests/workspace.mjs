import { randomBytes, randomUUID } from "node:crypto";
import { test } from "node:test";
import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const origin = "http://localhost:3000";
const productQuestion = "Top 5 products in 2018";
const verified = "Verified — both paths agree";
const button = (scope, name) =>
  scope.getByRole("button", { name, exact: true });

async function signUp(page, email, password) {
  await page.goto(origin);
  await page.getByRole("link", { name: "Get started free" }).click();
  await page.getByLabel("First name").fill("Test");
  await page.getByLabel("Last name").fill("User");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("checkbox").check();
  await button(page, "Create account").click();
  await page.waitForURL(origin + "/app");
}

async function checkAnswer(page) {
  const main = page.getByRole("main");
  await button(main, productQuestion).click();
  await main.getByText(verified).waitFor();
  const product = main.getByRole("article").first();
  assert.match(await product.innerText(), /R\$ [\d,.]+ in item revenue/);
  await button(product, "Data").click();
  await product.getByRole("columnheader", { name: "Revenue" }).waitFor();
  await button(product, "Chart").click();
  await button(product, "Pandas path").click();
  await product.getByText(/df\.groupby/).waitFor();
  await button(product, "Flag this answer").click();
  await button(product, "Remove flag").waitFor();
  await main
    .getByRole("textbox", { name: "Question" })
    .fill("What about 2017?");
  await button(main, "Send question").click();
  await main.getByText(verified).nth(1).waitFor();
  await page.reload();
  await main.getByText(verified).nth(1).waitFor();
  await button(product, "Remove flag").waitFor();
  await button(page, "+ New query").click();
  await main
    .getByRole("textbox", { name: "Question" })
    .fill("What was our highest selling product yesterday?");
  await button(main, "Send question").click();
  await main.getByLabel("Sales date").fill("2018-01-15");
  await button(main, "Compare products").click();
  await main.getByText(verified).waitFor();
  assert.equal(await main.getByRole("article").count(), 2);
}

async function checkSettings(page) {
  await button(page, "Dashboard").click();
  await button(page.getByRole("main"), productQuestion).click();
  await page.getByText(verified).nth(1).waitFor();
  await page.goBack();
  await page.getByRole("heading", { name: "Dashboard" }).waitFor();
  await button(page, "Settings").click();
  await page.getByLabel(/Appearance/).selectOption("Dark");
  await page.getByText("Saved", { exact: true }).waitFor();
  await page.getByRole("switch").click();
  await page.getByRole("switch", { checked: false }).waitFor();
  await button(page, "Log out").click();
  await page.waitForURL(origin + "/login");
}

async function mobileSignIn(page, email, password) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await button(page, "Log in").click();
  await button(page, "Open menu").click();
  await button(page, "Dashboard").click();
  await button(page.getByRole("main"), productQuestion).click();
  await page.getByText(verified).nth(1).waitFor();
  assert.equal(
    await page.getByRole("button", { name: "Show generated code" }).count(),
    2,
  );
  await page.locator(".workspace.dark").waitFor();
  assert.equal(
    await page
      .getByRole("main")
      .evaluate((el) => el.scrollWidth <= el.clientWidth),
    true,
  );
}

test(
  "Account, verified sales, date correction, private history and mobile preferences",
  { timeout: 120000 },
  async (t) => {
    const browser = await chromium.launch({
      channel: "chrome",
      headless: true,
    });
    t.after(() => browser.close());
    const page = await browser.newPage();
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    const email = randomUUID() + "@example.org";
    const password = randomBytes(24).toString("base64url");
    await signUp(page, email, password);
    await checkAnswer(page);
    await checkSettings(page);
    await mobileSignIn(page, email, password);
    assert.deepEqual(errors, []);
  },
);
