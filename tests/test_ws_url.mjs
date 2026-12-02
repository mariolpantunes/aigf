// Node test (no browser) of GameClient.wsUrl. Run: node --test tests/test_ws_url.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
import { resolve } from "node:path";

const mod = await import(
  pathToFileURL(resolve(import.meta.dirname, "../src/aigf/frontend/framework.js")).href
);
const { GameClient } = mod;

function url(location, port) {
  globalThis.window = { location };
  return GameClient.wsUrl(port);
}

test("http with a port", () => {
  assert.equal(url({ protocol: "http:", hostname: "example.org", port: "9000" }), "ws://example.org:9000/ws");
});
test("https without a port", () => {
  assert.equal(url({ protocol: "https:", hostname: "example.org", port: "" }), "wss://example.org/ws");
});
test("http without a port", () => {
  assert.equal(url({ protocol: "http:", hostname: "example.org", port: "" }), "ws://example.org/ws");
});
test("explicit port overrides the page port", () => {
  assert.equal(url({ protocol: "http:", hostname: "example.org", port: "9000" }, 8765), "ws://example.org:8765/ws");
  assert.equal(url({ protocol: "https:", hostname: "example.org", port: "" }, 8765), "wss://example.org:8765/ws");
});
test("file:// falls back to localhost:8765", () => {
  assert.equal(url({ protocol: "file:", hostname: "", port: "" }), "ws://localhost:8765/ws");
  assert.equal(url({ protocol: "file:", hostname: "", port: "" }, 9001), "ws://localhost:9001/ws");
});
test("IPv6 hostname keeps its brackets (as window.location.hostname gives them)", () => {
  assert.equal(url({ protocol: "http:", hostname: "[::1]", port: "8765" }), "ws://[::1]:8765/ws");
});
