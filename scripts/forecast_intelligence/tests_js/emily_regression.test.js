// Existing Emily page must still render from the live snapshot after the Forecast Intelligence link was added.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const pub = path.resolve(__dirname, "../../../public");

test("emily.js renders the live snapshot and links to Forecast Intelligence", async () => {
  const root = { innerHTML: "" };
  const els = {};
  const document = { getElementById: (id) => (id === "emily-live-root" ? root : (els[id] = els[id] || { innerHTML: "", textContent: "" })) };
  const history = JSON.parse(fs.readFileSync(path.join(pub, "emily-history.json"), "utf8"));
  const ctx = { window: {}, document, fetch: async () => ({ ok: true, json: async () => history }), Intl, Date, Math, Number, String, Array, JSON, console };
  ctx.window = ctx;
  vm.createContext(ctx);
  for (const f of ["emily-live.js", "emily-research-ledger.js", "emily.js"]) {
    vm.runInContext(fs.readFileSync(path.join(pub, f), "utf8"), ctx, { filename: f });
  }
  await new Promise((r) => setTimeout(r, 20));
  assert.ok(root.innerHTML.length > 5000, "Emily rendered");
  assert.ok(root.innerHTML.includes('href="/forecast-intelligence"'));
  assert.ok(root.innerHTML.includes("emily-status-grid"));
  assert.ok(!/>undefined</.test(root.innerHTML));
});

test("every public script still parses", () => {
  const files = fs.readdirSync(pub).filter((f) => f.endsWith(".js"));
  for (const f of files) {
    assert.doesNotThrow(() => new vm.Script(fs.readFileSync(path.join(pub, f), "utf8"), { filename: f }), f);
  }
});
