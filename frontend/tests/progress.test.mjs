import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";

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
