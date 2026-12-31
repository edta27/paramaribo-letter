// The browser calculator must give exactly the Python engine's answer.
const test = require("node:test");
const assert = require("node:assert");
const path = require("node:path");
const { execFileSync } = require("node:child_process");
const FIStress = require("../../../public/fi-stress.js");

const scripts = path.resolve(__dirname, "../..");
const params = {
  available: true,
  beta_down: [1.2, 1.6, 2.1],
  beta_up: [0.9, 1.3, 1.8],
  residual_quantiles: { q01: -0.9, q05: -0.55, q10: -0.38, q25: -0.15, q50: 0.01, q75: 0.18 },
};

test("JS stress range matches the Python engine", () => {
  const cases = [];
  for (const level of [20000, 35000, 47000, 60000, 90000]) {
    for (const cond of ["normal", "tightening", "stressed", "crisis"]) cases.push([level, cond]);
  }
  const py = `
import json, sys
sys.path.insert(0, ${JSON.stringify(scripts)})
from forecast_intelligence.crypto_stress import stress_range
params = json.loads(sys.argv[1]); cases = json.loads(sys.argv[2])
print(json.dumps([stress_range(params, 0.003, 47000.0, lvl, cond) for lvl, cond in cases]))`;
  const out = JSON.parse(execFileSync("python3", ["-c", py, JSON.stringify(params), JSON.stringify(cases)]).toString());
  cases.forEach(([level, cond], i) => {
    const js = FIStress.stressRange(params, 0.003, 47000, level, cond);
    assert.ok(Math.abs(js[0] - out[i][0]) / out[i][0] < 1e-12, `${level} ${cond} low`);
    assert.ok(Math.abs(js[1] - out[i][1]) / out[i][1] < 1e-12, `${level} ${cond} high`);
    assert.ok(js[0] < js[1]);
  });
});

test("calculator refuses bad input instead of guessing", () => {
  assert.throws(() => FIStress.stressRange(params, 0.003, 47000, -5, "normal"));
  assert.throws(() => FIStress.stressRange(params, 0.003, 47000, 40000, "panic"));
  assert.throws(() => FIStress.stressRange({ available: false }, 0.003, 47000, 40000, "normal"));
});
