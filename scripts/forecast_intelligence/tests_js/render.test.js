// Render the page from a pipeline output built on synthetic data and check it is complete and honest.
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const fs = require("node:fs");
const os = require("node:os");
const { execFileSync } = require("node:child_process");
const page = require("../../../public/forecast-intelligence.js");

const scripts = path.resolve(__dirname, "../..");
function build(extra) {
  const out = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "fi-")), "fi.json");
  const py = `
import sys, json, random, math, tempfile
from pathlib import Path
from datetime import datetime, timezone, date, timedelta
sys.path.insert(0, ${JSON.stringify(scripts)})
from forecast_intelligence import controller
from forecast_intelligence.tests import fixtures as fx
now = datetime(2026, 12, 11, 15, 30, tzinfo=timezone.utc) + timedelta(days=${extra.daysLater || 0})
rng = random.Random(4)
btc = [(d, p * math.exp(0.03 * rng.gauss(0, 1))) for d, p in fx.cycle_series()]
pengu = fx.random_walk(date(2025, 12, 11), 365, 0.009, 0.06, 3)
root = Path(tempfile.mkdtemp())
if ${extra.withData ? "True" : "False"}:
    data = fx.write_data_dir(root, btc, pengu, now)
else:
    data = root / "data"; data.mkdir()
pub = fx.write_public_dir(root, now, btc[-1][1])
res = root / "research"; res.mkdir()
o = controller.run(now=now, offline=True, publish=False, public_dir=pub, research_dir=res, data_dir=data, ledger_path=root / "l.jsonl", skip_backtest=True)
controller.write_outputs(o, Path(sys.argv[1]), root / "l.jsonl", root / "pl.json")`;
  execFileSync("python3", ["-c", py, out]);
  return JSON.parse(fs.readFileSync(out, "utf8"));
}
const text = (html) => html.replace(/<[^>]+>/g, " ");

test("full build renders every section without NaN or undefined", () => {
  const html = page.render(build({ withData: true }));
  for (const id of ["fi-exec", "fi-regimes", "fi-crisis", "fi-liquidity", "fi-cycle", "fi-forecasts", "fi-scenarios", "fi-crypto",
    "fi-challenger", "fi-invalidation", "fi-ledger", "fi-calibration", "fi-sources"]) {
    assert.ok(html.includes(`id="${id}"`), id);
  }
  const t = text(html);
  assert.ok(!/\bNaN\b/.test(t), "NaN in page");
  assert.ok(!/\bundefined\b/.test(t), "undefined in page");
  assert.ok(t.includes("Preview · not recorded"));
  assert.ok(t.includes("Conditional") || t.includes("conditional"));
  assert.ok(t.includes("not a probability") || t.includes("Indices, not probabilities"));
});

test("data-less build says what is missing instead of inventing numbers", () => {
  const d = build({ withData: false });
  const t = text(page.render(d));
  assert.ok(t.includes("BTC daily history not fetched yet"));
  assert.ok(!/\bNaN\b/.test(t));
  assert.ok(!/\bundefined\b/.test(t));
  assert.equal(d.forecasts.BTC.available, false);
  assert.equal(d.ledger.pending_batch_size, 0);
});

test("untrusted strings are escaped", () => {
  assert.equal(page.esc('<script>"x"</script>'), "&lt;script&gt;&quot;x&quot;&lt;/script&gt;");
  assert.equal(page.usd(-50e6), "−$50.0M");
  assert.equal(page.usd(null), "—");
});
