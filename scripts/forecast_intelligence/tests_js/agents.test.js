const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const read = file => fs.readFileSync(path.resolve(__dirname, "../../../public", file), "utf8");
const agents = read("agents.html");
const sections = new Set(Array.from(agents.matchAll(/href="\/forecast-intelligence#([^"]+)"/g), m => m[1]));

test("Agents workflow links and accessible labels point to unique sections", () => {
  const ids = Array.from(agents.matchAll(/\bid="([^"]+)"/g), m => m[1]);
  assert.equal(ids.length, new Set(ids).size);
  for (const [, id] of agents.matchAll(/(?:href="#|aria-labelledby=")([^"]+)"/g)) {
    assert.ok(ids.includes(id), id);
  }
  for (const id of ["fi-systemic", "fi-challenger", "fi-ledger", "fi-calibration"]) {
    assert.ok(sections.has(id), id);
  }
  assert.ok(agents.includes('href="/btc-pengu-forecast-audit"'));
});

test("Forecast Intelligence follows Agents links after async rendering and ignores unknown fragments", async () => {
  const script = new vm.Script(read("forecast-intelligence.js"));
  for (const id of [...sections, "missing"]) {
    const jumps = [];
    const el = { innerHTML: "", querySelector: () => null, contains: node => node === target };
    const target = { scrollIntoView: () => jumps.push(id) };
    const document = {
      getElementById(name) {
        if (name === "fi-root") return el;
        return name === id && el.innerHTML.includes('id="' + name + '"') ? target : null;
      }
    };
    script.runInNewContext({
      window: { location: { hash: "#" + id } }, document,
      fetch: async () => ({ ok: true, json: async () => ({}) })
    });
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(el.innerHTML.includes('id="fi-ledger"'));
    assert.deepEqual(jumps, id === "missing" ? [] : [id]);
  }
});
