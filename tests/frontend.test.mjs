// All frontend tests. Run from frontend/: npm test
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { after, before, describe, test } from "node:test";
import { pathToFileURL } from "node:url";

// Packages live in frontend/node_modules, which Node cannot find from tests/.
const require = createRequire(new URL("../frontend/package.json", import.meta.url));
const load = (name) => import(pathToFileURL(require.resolve(name)).href);
const { createServer } = await load("vite");
const { createElement } = require("react");
const { renderToStaticMarkup } = require("react-dom/server");
const { chromium } = require("playwright-core");

describe("progress", () => {
let server;
let mergeEvents;

before(async () => {
  server = await createServer({ server: { middlewareMode: true }, appType: "custom" });
  ({ mergeEvents } = await server.ssrLoadModule("/src/utils/progress.ts"));
});
after(() => server.close());

const event = (sequence, state, task_id = "ats_review:0:ats", attempt = 1, run_id = "r") => ({
  run_id, sequence, state, task_id, attempt, stage: "ats_review", revision: 0,
  timestamp: sequence, message: "",
});

test("late events never reopen a finished task", () => {
  const rows = mergeEvents([], [event(3, "done"), event(2, "active")], "r");
  assert.deepEqual(rows.map((item) => item.state), ["done"]);
  assert.equal(mergeEvents(rows, [event(4, "failed")], "r")[0].state, "done");
});

test("parallel tasks of one stage stay separate and other runs are ignored", () => {
  const rows = mergeEvents(
    [], [event(1, "active", "a"), event(2, "failed", "b"), event(3, "done", "a", 1, "old")], "r");
  assert.deepEqual(rows.map((item) => item.state), ["active", "failed"]);
});

test("a new attempt replaces the finished one", () => {
  const rows = mergeEvents([event(1, "failed")], [event(2, "active", undefined, 2)], "r");
  assert.equal(rows[0].state, "active");
  assert.equal(rows[0].attempt, 2);
});
});

describe("projects", () => {
let server;
let rules;

before(async () => {
  server = await createServer({ server: { middlewareMode: true }, appType: "custom" });
  rules = await server.ssrLoadModule("/src/utils/projects.ts");
});
after(() => server.close());

const saved = {
  id: "prj-1",
  title: "Kit",
  github: "https://github.com/a/kit",
  live_demo: "",
  technologies: ["Python", "FastAPI"],
  highlights: ["Built it, then tested it.", "Shipped it."],
  keywords: ["python"],
  metrics: ["Handles 10 requests"],
  featured: false,
};

test("projects are selected unless disabled or excluded", () => {
  assert.equal(rules.isSelected({}), true);
  assert.equal(rules.isSelected({ enabled: true }), true);
  assert.equal(rules.isSelected({ enabled: false, featured: true }), false);
  assert.equal(rules.isSelected({ enabled: true, excluded: true }), false);
  assert.equal(rules.isSelected({ enabled: "false" }), false);
});

test("the edit form holds the whole record and saves only what changed", () => {
  const form = rules.toForm(saved);
  assert.equal(form.technologies, "Python, FastAPI");
  assert.equal(form.highlights, "Built it, then tested it.\nShipped it.");
  assert.equal(form.metrics, "Handles 10 requests");
  assert.deepEqual(rules.changedFields(form, form), { title: "Kit" });

  const changes = {
    title: ["Kit 2", "Kit 2"],
    github: ["https://github.com/a/kit2", "https://github.com/a/kit2"],
    live_demo: ["https://kit.example", "https://kit.example"],
    technologies: ["Go, SQL", ["Go", "SQL"]],
    highlights: ["One\n\nTwo", ["One", "Two"]],
    keywords: ["a, b", ["a", "b"]],
    architecture: ["Layered", "Layered"],
    metrics: ["", []],
    description: ["About", "About"],
    featured: [true, true],
  };
  for (const [key, [typed, stored]] of Object.entries(changes)) {
    const patch = rules.changedFields(form, { ...form, [key]: typed });
    assert.deepEqual(patch[key], stored, key);
    assert.ok(!("enabled" in patch) && !("id" in patch));
    assert.equal(Object.keys(patch).length, key === "title" ? 1 : 2, key);
  }
});

test("editing and creating use the same validation", () => {
  const form = rules.toForm(saved);
  assert.equal(rules.validateProject(form), null);
  for (const key of ["title", "github", "technologies", "highlights", "keywords"]) {
    assert.ok(rules.validateProject({ ...form, [key]: " " }), key);
  }
  assert.ok(rules.validateProject({ ...form, github: "http://example.com" }));
  assert.ok(rules.validateProject({ ...form, live_demo: "javascript:alert(1)" }));
});

test("a new record omits empty optional fields", () => {
  const record = rules.toRecord({ ...rules.EMPTY_PROJECT, title: "New" });
  assert.equal(record.title, "New");
  assert.ok(!("architecture" in record) && !("metrics" in record));
  assert.ok(!("description" in record) && !("enabled" in record));
});
});

describe("urls", () => {
let server;
let isWebUrl;

before(async () => {
  server = await createServer({ server: { middlewareMode: true }, appType: "custom" });
  ({ isWebUrl } = await server.ssrLoadModule("/src/utils/urls.ts"));
});
after(() => server.close());

test("only HTTP and HTTPS URLs are accepted", () => {
  assert.ok(isWebUrl("https://example.com/A?b=1&c=%20#d"));
  assert.ok(isWebUrl("http://example.com"));
  for (const bad of ["", undefined, "javascript:alert(1)", "data:text/html,x",
    "example.com", "https://", "https://a b.com", " https://a.com"]) {
    assert.equal(isWebUrl(bad), false, String(bad));
  }
});
});

describe("reviewPanel", () => {
let server;
let Panel;

before(async () => {
  server = await createServer({ server: { middlewareMode: true }, appType: "custom" });
  Panel = (await server.ssrLoadModule("/src/components/ReviewPanel.tsx")).default;
});
after(() => server.close());

const set = (hr) => ({
  scores: {
    ats: { score: 80, available: true },
    hr: { score: hr, available: hr !== null },
    technical: { score: 90, available: true },
  },
});

const html = (status, hr = 91) =>
  renderToStaticMarkup(
    createElement(Panel, {
      result: {
        verification: {
          status,
          checks: { visual_review: status === "verified" ? "pass" : "unavailable" },
          scores: { initial: null, selected: set(70), final: [], changes: [] },
          title_check: {},
          correction_log: [],
          unavailable_checks: [],
          variants: [
            {
              variant: "resume",
              artifact_id: "a".repeat(64),
              draft_version: "d".repeat(32),
              checks: [],
              coverage: {},
              removed: [],
              fit_report: [],
              score_set: set(hr),
              visual_review: { status: "unavailable", reason: "" },
              final_review: null,
              layout_review: null,
            },
          ],
        },
      },
    })
  );

test("only a verified result says every check passed", () => {
  assert.match(html("verified"), /all required final checks passed/);
  for (const status of ["limited", "needs_revision", "failed"]) {
    assert.doesNotMatch(html(status), /checks passed/);
  }
});

test("a missing final score is shown as unavailable", () => {
  assert.match(html("limited", null), /Final HR review:(<!-- -->| )*Unavailable/);
  assert.match(html("limited", 91), /Final HR review:(<!-- -->| )*91/);
});

test("file ids are shortened for display", () => {
  assert.ok(!html("limited").includes("a".repeat(13)));
});
});

describe("resumeModule", () => {
test("highlight controls every resume payload and invalidates previous results", async (t) => {
  const server = await createServer({ server: { host: "127.0.0.1", port: 0 } });
  t.after(() => server.close());
  await server.listen();
  const browser = await chromium.launch({ executablePath: process.env.RESUME_TEST_CHROME });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(10000);
  const requests = [];
  await page.route("**/ai/providers", route => route.fulfill({ json: {
    default: "gemini", gemini: { available: true }, meta: {}, openrouter: {},
  }}));
  await page.route("**/generate/runs", route => {
    requests.push(route.request().postDataJSON());
    return route.fulfill({ json: { run_id: "test" } });
  });
  await page.route("**/generate/runs/test?*", route => route.fulfill({
    json: { terminal: true, events: [], result: { ats_score: 80 } },
  }));
  const url = server.resolvedUrls.local[0];
  await page.route(url, async route => route.fulfill({
    contentType: "text/html",
    body: await server.transformIndexHtml("/", `
      <div id="root"></div><script type="module">
        import { createElement as h } from "react";
        import { createRoot } from "react-dom/client";
        import Resume from "/src/modules/resume/ResumeModule.tsx";
        import { ToastProvider } from "/src/context/ToastContext.tsx";
        createRoot(document.querySelector("#root")).render(h(ToastProvider, null, h(Resume)));
      </script>`),
  }));
  await page.goto(url);
  const toggle = page.getByRole("checkbox", { name: /Bold the job keywords/ });
  const stale = page.getByText(/Inputs changed after/);
  for (const [mode, name] of [
    ["default", "Default resume"],
    ["jd", "Paste job description"],
    ["title", "Enter job title"],
  ]) {
    await page.getByRole("tab", { name }).click();
    if (mode === "jd") await page.locator("textarea").fill("Seeking a Python developer with SQL experience.");
    if (mode === "title") await page.getByPlaceholder(/e.g. Backend/).fill("Backend Developer");
    assert.equal(await toggle.isEnabled(), true);
    assert.equal(await toggle.isChecked(), true);
    for (const value of [false, true]) {
      if ((await toggle.isChecked()) !== value) {
        await toggle.evaluate((element) => element.click());
      }
      assert.equal(await toggle.isChecked(), value);
      if (value) await stale.waitFor();
      const posted = page.waitForRequest("**/generate/runs");
      await page.getByRole("button", { name: /Generate with/ }).click();
      await posted;
      await page.getByText("Your results").waitFor();
      await stale.waitFor({ state: "hidden" });
      assert.equal(requests.at(-1).mode, mode);
      assert.equal(requests.at(-1).payload.highlight, value);
    }
    const photo = page.getByRole("checkbox", { name: /Photo resume/ });
    for (const value of [false, true]) {
      await photo.evaluate((element) => element.click());
      await stale.waitFor();
      const posted = page.waitForRequest("**/generate/runs");
      await page.getByRole("button", { name: /Generate with/ }).click();
      await posted;
      await stale.waitFor({ state: "hidden" });
      assert.equal(requests.at(-1).payload.include_photo, value);
    }
  }
});
});
