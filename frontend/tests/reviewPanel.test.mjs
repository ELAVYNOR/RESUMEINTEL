// Status and score mapping of the review panel. Run: npm test
import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { createServer } from "vite";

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
