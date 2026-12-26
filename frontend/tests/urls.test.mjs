import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { createServer } from "vite";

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
