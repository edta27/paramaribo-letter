/* Forecast Intelligence stress calculator.
 * Mirrors scripts/forecast_intelligence/crypto_stress.py::stress_range exactly; a test compares both.
 * Output is a conditional range ("if BTC were at X under condition Y"), never a probability. */
(function (root) {
  "use strict";

  var CONDITIONS = {
    normal: ["q25", "q75"],
    tightening: ["q10", "q50"],
    stressed: ["q05", "q25"],
    crisis: ["q01", "q10"]
  };

  function stressRange(params, x0, btc0, btcLevel, condition) {
    if (!params || !params.available) throw new Error("stress parameters unavailable");
    if (!(x0 > 0) || !(btc0 > 0) || !(btcLevel > 0)) throw new Error("prices must be positive");
    var band = CONDITIONS[condition];
    if (!band) throw new Error("unknown liquidity condition: " + condition);
    var r = Math.log(btcLevel / btc0);
    var betas = r < 0 ? params.beta_down : params.beta_up;
    var m1 = betas[0] * r;
    var m2 = betas[2] * r;
    var q = params.residual_quantiles;
    var low = Math.min(m1, m2) + q[band[0]];
    var high = Math.max(m1, m2) + q[band[1]];
    if (high < low) { var t = low; low = high; high = t; }
    return [x0 * Math.exp(low), x0 * Math.exp(high)];
  }

  var api = { stressRange: stressRange, CONDITIONS: CONDITIONS };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.FIStress = api;
})(typeof window !== "undefined" ? window : this);
