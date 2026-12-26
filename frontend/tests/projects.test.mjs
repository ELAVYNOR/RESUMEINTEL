import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";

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
