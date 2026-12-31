import { randomBytes, randomUUID } from "node:crypto";
import { test } from "node:test";
import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const origin = "http://localhost:3000";
const productQuestion = "Top 5 products in 2018";
const verified = "Verified — both paths agree";

test("Sample sizes and omitted ties stay visible in charts, tables and copies", async (t) => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 375, height: 820 } });
  const id = randomUUID();
  const question = "Average review score by state";
  const rows = [
    { label: "AC", value: 5, sample_size: 9 },
    { label: "BA", value: 4.5, sample_size: 10, ties_omitted: 1 },
  ];
  const part = {
    question,
    measure: "rating",
    group: "state",
    period: "",
    matched: true,
    sql: rows,
    python: rows,
    sql_code: "",
    python_code: "",
  };
  const result = {
    parts: [part],
    status: "Verified",
    language: "English",
    explanation: "",
  };
  await page.route(origin + "/api/me", (route) =>
    route.fulfill({
      json: {
        first_name: "Test",
        last_name: "User",
        language: "English",
        theme: "Light",
        show_code: false,
      },
    }),
  );
  await page.route(origin + "/api/history", (route) =>
    route.fulfill({
      json: {
        history: [],
        chats: [],
        starters: [],
        stats: {},
        frontier: false,
      },
    }),
  );
  await page.route(origin + "/api/history/" + id + "/thread", (route) =>
    route.fulfill({
      json: [{ id, thread_id: id, question, result, flagged: false }],
    }),
  );
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "clipboard", {
      value: {
        writeText: async (text) => {
          window.testCopy = text;
        },
      },
    });
  });
  await page.goto(origin + "/app#Chat/" + id);
  const figure = page.locator("figure");
  await figure.waitFor({ timeout: 10000 });
  for (const view of ["Data", "Chart"]) {
    assert.equal(await figure.locator(".sample").count(), 2);
    assert.equal(await figure.locator(".small-sample").count(), 1);
    assert.match(
      await figure.locator(".small-sample").innerText(),
      /9 reviews.*Small sample/,
    );
    assert.match(await figure.innerText(), /10 reviews/);
    assert.match(
      await figure.innerText(),
      /1 more state tied at the cutoff of 4\.5/,
    );
    assert.match(await page.locator(".answer").innerText(), /ranked first/);
    assert.ok(await figure.evaluate((el) => el.scrollWidth <= el.clientWidth));
    await button(figure, view).click();
  }
  await button(page.locator(".answer footer"), "Copy").click();
  const text = await page.evaluate(() => window.testCopy);
  assert.match(text, /9 reviews.*Small sample/);
  assert.match(text, /1 more state tied at the cutoff of 4\.5/);
  assert.doesNotMatch(text, /10 reviews.*Small sample/);
});
const button = (scope, name) =>
  scope.getByRole("button", { name, exact: true });
const passwordBox = (page, name) => page.getByLabel(name, { exact: true });

async function checkToggle(page, label, value) {
  const input = passwordBox(page, label);
  const show = button(page, "Show " + label.toLowerCase());
  assert.equal(await input.getAttribute("type"), "password");
  assert.equal(
    await show.getAttribute("aria-controls"),
    await input.getAttribute("id"),
  );
  assert.equal(await show.getAttribute("type"), "button");
  const box = await show.boundingBox();
  assert.ok(box.width >= 44 && box.height >= 44);
  await input.fill(value);
  await show.click();
  assert.equal(await input.getAttribute("type"), "text");
  assert.ok((await input.inputValue()) === value);
  await button(page, "Hide " + label.toLowerCase()).press("Enter");
  assert.equal(await input.getAttribute("type"), "password");
  assert.ok((await input.inputValue()) === value);
  return input;
}

async function checkPasswordError(page, input, text) {
  await button(page, "Save changes").click();
  const alert = page
    .locator(".security")
    .getByRole("alert")
    .filter({ hasText: text });
  await alert.waitFor();
  assert.equal(await input.getAttribute("aria-invalid"), "true");
  assert.equal(
    await input.getAttribute("aria-describedby"),
    await alert.getAttribute("id"),
  );
  await page.locator('.security input[aria-invalid="true"]:focus').waitFor();
  const box = await alert.boundingBox();
  const main = await page.getByRole("main").boundingBox();
  assert.ok(box.y >= main.y && box.y + box.height <= main.y + main.height);
}

async function signUp(page, email, password) {
  await page.goto(origin);
  await page.getByRole("link", { name: "Get started free" }).click();
  await page.getByLabel("First name").fill("Test");
  await page.getByLabel("Last name").fill("User");
  await page.getByLabel("Work email").fill(email);
  await checkToggle(page, "Password", password);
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

async function checkPasswordWait(page) {
  const section = page.locator(".security");
  const desktop = page.viewportSize();
  await page.setViewportSize({ width: 390, height: 720 });
  await page.route(
    origin + "/api/password",
    (route) =>
      route.fulfill({
        status: 429,
        headers: { "Retry-After": "4" },
        json: { detail: "Please wait 4 seconds before trying again." },
      }),
    { times: 1 },
  );
  const save = button(section, "Save changes");
  await save.evaluate((el) => el.scrollIntoView({ block: "end" }));
  await save.click();
  const alert = section.getByRole("alert");
  await alert.filter({ hasText: "Your password has not changed." }).waitFor();
  const retry = section.getByRole("button", { name: /Try again in [1-4]s/ });
  assert.ok(await retry.isDisabled());
  await page.waitForFunction(
    () => {
      const button = document.querySelector('.security button[type="submit"]');
      return (
        button?.disabled && button.getBoundingClientRect().bottom <= innerHeight
      );
    },
    undefined,
    { timeout: 3500 },
  );
  await save.waitFor();
  await page.setViewportSize(desktop);
  assert.equal(await alert.count(), 0);
  assert.equal(await section.locator("output").count(), 0);
}

async function checkSettings(page, password) {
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
  await button(page, "Change password").click();
  const current = await checkToggle(
    page,
    "Current password",
    password.slice(0, 7),
  );
  const field = await checkToggle(
    page,
    "New password",
    randomBytes(4).toString("hex") + "G!",
  );
  await button(page, "Show current password").click();
  assert.equal(await field.getAttribute("type"), "password");
  await checkPasswordError(page, current, /current password is incorrect/);
  assert.equal(await current.getAttribute("type"), "password");
  await current.fill(password);
  assert.equal(await page.locator(".security").getByRole("alert").count(), 0);
  await field.fill(password);
  await checkPasswordError(page, field, /different from your current password/);
  const next = randomBytes(3).toString("hex") + "G!";
  await field.fill(next.slice(1));
  assert.ok(await field.evaluate((el) => el.validity.tooShort));
  await checkPasswordError(page, field, /at least 8 characters/);
  await field.fill(next);
  await checkPasswordWait(page);
  await button(page, "Save changes").click();
  await page
    .locator(".security")
    .getByText("Password changed. Other sessions were signed out.")
    .waitFor();
  await button(page, "Change password").click();
  await current.fill(next);
  await field.fill(password);
  await checkPasswordError(page, field, /last three passwords/);
  await button(page, "Cancel").click();
  assert.equal(await page.locator(".security").getByRole("alert").count(), 0);
  const logout = button(page, "Log out");
  assert.ok((await logout.boundingBox()).height >= 44);
  await logout.focus();
  await page.keyboard.press("Enter");
  await page.waitForURL(origin + "/login");
  assert.equal((await page.request.get(origin + "/api/me")).status(), 401);
  return next;
}

async function mobileSignIn(page, email, password) {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByLabel("Email").fill(email);
  await checkToggle(page, "Password", password);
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

async function chatControls(page) {
  await button(page, "Open menu").click();
  const options = (name) => button(page, "Options for " + name);
  await options(productQuestion).click();
  await button(page, "Rename").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Chat name").fill("Product report");
  await button(dialog, "Rename chat").click();
  await options("Product report").click();
  await button(page, "Pin").click();
  await page.locator(".recent [aria-label=Pinned]").waitFor();
  await page.reload();
  await button(page, "Open menu").click();
  assert.equal(
    await page.locator(".chat-row").first().innerText(),
    "Product report",
  );
  await options("Product report").click();
  await button(page, "Unpin").click();
  await page
    .locator(".recent [aria-label=Pinned]")
    .waitFor({ state: "detached" });
  await options("Product report").click();
  await button(page, "Delete").click();
  await button(dialog, "Cancel").click();
  await options("Product report").click();
  await button(page, "Delete").click();
  await button(dialog, "Delete chat").click();
  await page
    .getByRole("heading", { name: "What would you like to know?" })
    .waitFor();
  await button(page, "Open menu").click();
  await options("Product report").waitFor({ state: "detached" });
  await button(page, "Settings").click();
}

async function removeAccount(page) {
  await button(page, "Delete account").click();
  const dialog = page.getByRole("dialog");
  const confirm = button(dialog, "Delete account");
  await dialog.getByRole("textbox").fill("delete");
  assert.equal(await confirm.isDisabled(), true);
  await page.keyboard.press("Escape");
  await button(page, "Delete account").click();
  assert.equal(await dialog.getByRole("textbox").inputValue(), "");
  await dialog.getByRole("textbox").fill("DELETE");
  await confirm.click();
  await page.waitForURL(origin + "/");
  await page.goto(origin + "/app");
  await page.waitForURL(origin + "/login");
}

test("Signup requests only an address and consumes the email fragment privately", async (t) => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const page = await browser.newPage();
  const email = randomUUID() + "@example.org";
  const token = randomBytes(40).toString("base64url");
  const requests = [];
  await page.route(origin + "/api/options", (route) =>
    route.fulfill({
      json: { google: false, mail: true, sample_signup: false },
    }),
  );
  await page.route(origin + "/api/signup**", (route) => {
    requests.push(route.request().postDataJSON());
    return route.fulfill({ json: { ok: true } });
  });
  await page.route(origin + "/app", (route) =>
    route.fulfill({ body: "Signed in" }),
  );
  await page.goto(origin + "/signup");
  await page.getByLabel("Work email").fill(email);
  await page.getByRole("checkbox").check();
  await button(page, "Send verification link").click();
  await page.getByText(/check your inbox/).waitFor();
  assert.deepEqual(requests, [{ email }]);
  await page.goto(origin + "/verify#" + token);
  await page.waitForURL(origin + "/verify");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("First name").fill("Test");
  await page.getByLabel("Last name").fill("User");
  await checkToggle(page, "Password", randomBytes(24).toString("base64url"));
  await page.getByRole("checkbox").check();
  await button(page, "Create account").click();
  await page.waitForURL(origin + "/app");
  assert.equal(requests[1].token, token);
  assert.equal(requests[1].email, email);
});

test("Recovery asks for email first and reveals each reset field independently", async (t) => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 320, height: 568 } });
  await page.route(origin + "/api/options", (route) =>
    route.fulfill({
      json: { mail: true, google: false, sample_signup: false },
    }),
  );
  await page.goto(origin + "/forgot");
  await button(page, "Send reset link").waitFor();
  assert.equal(await page.locator(".password-control").count(), 0);
  const token = randomBytes(40).toString("base64url");
  const password = randomBytes(18).toString("hex");
  const requests = [];
  await page.route(origin + "/api/reset", (route) => {
    requests.push(route.request().postDataJSON());
    return route.fulfill({ json: { ok: true } });
  });
  await page.goto(origin + "/reset#" + token);
  await page.waitForURL(origin + "/reset");
  const first = await checkToggle(page, "New password", password);
  const confirm = await checkToggle(
    page,
    "Confirm password",
    password.slice(1),
  );
  await button(page, "Show confirm password").click();
  assert.equal(await first.getAttribute("type"), "password");
  await button(page, "Save password").click();
  await page.getByText("The passwords do not match.").waitFor();
  assert.equal(requests.length, 0);
  assert.equal(await confirm.getAttribute("type"), "password");
  await confirm.fill(password);
  await button(page, "Save password").click();
  await page.waitForURL(origin + "/login?reset=done");
  assert.deepEqual(requests, [{ password, token }]);
});

test("Google sign-in shows the local logo and respects signup consent", async (t) => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  t.after(() => browser.close());
  const page = await browser.newPage();
  await page.route(origin + "/api/options", (route) =>
    route.fulfill({ json: { google: true, mail: true } }),
  );
  await page.route(origin + "/api/google", (route) =>
    route.fulfill({
      contentType: "text/plain",
      body: "Google sign-in started",
    }),
  );
  let lastNonce;
  for (const [path, width] of [
    ["login", 1280],
    ["signup", 360],
  ]) {
    await page.setViewportSize({ width, height: 844 });
    const response = await page.goto(origin + "/" + path);
    const policy = response.headers()["content-security-policy"];
    const scripts = policy
      .split("; ")
      .find((part) => part.startsWith("script-src "));
    assert.doesNotMatch(scripts, /unsafe-inline|unsafe-eval/);
    const nonce = scripts.match(/'nonce-([^']+)'/)?.[1];
    assert.ok(nonce && nonce !== lastNonce);
    lastNonce = nonce;
    assert.equal(
      await page
        .locator("script[nonce]")
        .first()
        .evaluate((el) => el.nonce),
      nonce,
    );
    const google = button(page, "Continue with Google");
    const loaded = await google.evaluate(async (el) => {
      const background = getComputedStyle(el, "::before").backgroundImage;
      const logo = new Image();
      logo.src = background.slice(5, -2);
      await logo.decode();
      return (
        new URL(logo.src).origin === location.origin && logo.naturalWidth > 0
      );
    });
    assert.ok(loaded);
    if (path === "signup") {
      await google.click();
      const terms = page.getByRole("checkbox");
      assert.ok(await terms.evaluate((el) => el === document.activeElement));
      await terms.check();
    }
    await google.click();
    await page.waitForURL(origin + "/api/google");
  }
});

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
    const changedPassword = await checkSettings(page, password);
    await mobileSignIn(page, email, changedPassword);
    await chatControls(page);
    await removeAccount(page);
    assert.deepEqual(errors, []);
  },
);
