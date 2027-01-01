// Existing Emily page must still render from the live snapshot after the Forecast Intelligence link was added.
const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const pub = path.resolve(__dirname, "../../../public");

function readLive() {
  const liveText = fs.readFileSync(path.join(pub, "emily-live.js"), "utf8");
  return JSON.parse(liveText.split("window.EMILY_LIVE=")[1].trim().replace(/;$/, ""));
}

function withoutCarryFlags(data) {
  const copy = JSON.parse(JSON.stringify(data));
  for (const row of Object.values(copy.macro || {})) {
    if (row && typeof row === "object") {
      delete row.stale;
      delete row.observation_date;
      delete row.carried_from;
      delete row.source;
    }
  }
  if (copy.consumer) {
    delete copy.consumer.stale;
    delete copy.consumer.observation_date;
    delete copy.consumer.carried_from;
    delete copy.consumer.source;
  }
  if (copy.equity_rates) {
    delete copy.equity_rates.stale;
    delete copy.equity_rates.source;
  }
  return copy;
}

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

test("emily.js marks carried FRED prints stale with the original observation date", async () => {
  const data = withoutCarryFlags(readLive());
  data.macro.vix = { ...data.macro.vix, stale: true, observation_date: data.macro.vix.date };
  data.consumer = { ...data.consumer, stale: true, observation_date: data.consumer.date };
  const root = { innerHTML: "" };
  const els = {};
  const document = { getElementById: (id) => (id === "emily-live-root" ? root : (els[id] = els[id] || { innerHTML: "", textContent: "" })) };
  const history = JSON.parse(fs.readFileSync(path.join(pub, "emily-history.json"), "utf8"));
  const ctx = { window: {}, document, fetch: async () => ({ ok: true, json: async () => history }), Intl, Date, Math, Number, String, Array, JSON, Object, console };
  ctx.window = ctx;
  ctx.EMILY_LIVE = data;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(pub, "emily-research-ledger.js"), "utf8"), ctx, { filename: "emily-research-ledger.js" });
  vm.runInContext(fs.readFileSync(path.join(pub, "emily.js"), "utf8"), ctx, { filename: "emily.js" });
  await new Promise((r) => setTimeout(r, 20));
  assert.ok(root.innerHTML.includes("Some macro inputs are stale"));
  assert.ok(root.innerHTML.includes("stale — last observed " + data.macro.vix.date + " (FRED outage)"));
  assert.ok(root.innerHTML.includes("stale — last observed " + data.consumer.date + " (FRED outage)"));
  assert.ok(root.innerHTML.includes('class="emily-stale-badge"'));
  assert.ok(root.innerHTML.includes('role="status"'));
});

test("emily.js omits stale badges and the page notice when FRED prints are fresh", async () => {
  const data = withoutCarryFlags(readLive());
  const root = { innerHTML: "" };
  const els = {};
  const document = { getElementById: (id) => (id === "emily-live-root" ? root : (els[id] = els[id] || { innerHTML: "", textContent: "", hidden: false })) };
  const history = JSON.parse(fs.readFileSync(path.join(pub, "emily-history.json"), "utf8"));
  const ctx = { window: {}, document, fetch: async () => ({ ok: true, json: async () => history }), Intl, Date, Math, Number, String, Array, JSON, Object, console };
  ctx.window = ctx;
  ctx.EMILY_LIVE = data;
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(pub, "emily-research-ledger.js"), "utf8"), ctx, { filename: "emily-research-ledger.js" });
  vm.runInContext(fs.readFileSync(path.join(pub, "emily.js"), "utf8"), ctx, { filename: "emily.js" });
  await new Promise((r) => setTimeout(r, 20));
  assert.ok(!root.innerHTML.includes("FRED outage"));
  assert.ok(!root.innerHTML.includes("Some macro inputs are stale"));
  assert.ok(!root.innerHTML.includes("emily-stale-badge"));
});

test("emily.html no-JS fallback matches the published snapshot stale state", () => {
  const html = fs.readFileSync(path.join(pub, "emily.html"), "utf8");
  assert.ok(html.includes("<!-- emily-stale-fallback:start -->"));
  assert.ok(html.includes("<!-- emily-stale-fallback:end -->"));
  assert.ok(html.includes('id="emily-stale-fallback"'));
  const data = readLive();
  const stale = Object.values(data.macro || {}).some((row) => row && row.stale) || (data.consumer && data.consumer.stale) || (data.equity_rates && data.equity_rates.stale);
  if (!stale) {
    assert.ok(!html.includes("FRED outage"));
    assert.ok(!html.includes("Some macro inputs are stale"));
  } else {
    assert.ok(html.includes("Some macro inputs are stale"));
    assert.ok(html.includes("FRED outage"));
  }
});

test("Forecast Intelligence shows Emily stale badges and a page notice only when inputs are carried", () => {
  const page = require("../../../public/forecast-intelligence.js");
  const data = withoutCarryFlags(readLive());
  const fi = JSON.parse(fs.readFileSync(path.join(pub, "forecast-intelligence.json"), "utf8"));
  const previous = global.EMILY_LIVE;
  try {
    global.EMILY_LIVE = data;
    const fresh = page.render(fi);
    assert.ok(!fresh.includes("FRED outage"));
    assert.ok(!fresh.includes("Some macro inputs are stale"));

    const stale = JSON.parse(JSON.stringify(data));
    stale.macro.oil = { ...stale.macro.oil, stale: true, observation_date: stale.macro.oil.date };
    stale.macro.dollar = { ...stale.macro.dollar, stale: true, observation_date: stale.macro.dollar.date };
    global.EMILY_LIVE = stale;
    const html = page.render(fi);
    assert.ok(html.includes("Some macro inputs are stale"));
    assert.ok(html.includes("stale — last observed " + stale.macro.oil.date + " (FRED outage)"));
    assert.ok(html.includes("stale — last observed " + stale.macro.dollar.date + " (FRED outage)"));
    assert.ok(html.includes('id="src-emily-oil"'));
  } finally {
    if (previous === undefined) delete global.EMILY_LIVE;
    else global.EMILY_LIVE = previous;
  }
});

test("forecast-intelligence.html loads Emily's snapshot for stale labels", () => {
  const html = fs.readFileSync(path.join(pub, "forecast-intelligence.html"), "utf8");
  assert.ok(html.includes('src="/emily-live.js"'));
});

test("Emily daily workflow commits the no-JS fallback with the snapshot", () => {
  const workflow = fs.readFileSync(path.resolve(__dirname, "../../../.github/workflows/emily-daily.yml"), "utf8");
  assert.ok(workflow.includes("public/emily.html"));
});

test("every public script still parses", () => {
  const files = fs.readdirSync(pub).filter((f) => f.endsWith(".js"));
  for (const f of files) {
    assert.doesNotThrow(() => new vm.Script(fs.readFileSync(path.join(pub, f), "utf8"), { filename: f }), f);
  }
});
