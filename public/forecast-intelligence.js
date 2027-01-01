/* Forecast Intelligence page renderer. Reads /forecast-intelligence.json (built by
 * scripts/build_forecast_intelligence.py). Missing values render as "—", never as zero. */
(function (root) {
  "use strict";

  // ------------------------------------------------------------------ formatting
  var esc = function (v) {
    return String(v == null ? "—" : v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#039;");
  };
  var isNum = function (v) { return typeof v === "number" && isFinite(v); };
  var num = function (v, d) { return isNum(v) ? v.toLocaleString("en-US", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }) : "—"; };
  var pct = function (v, d) { return isNum(v) ? (v * 100).toFixed(d == null ? 0 : d) + "%" : "—"; };
  var signed = function (v, unit, d) {
    if (!isNum(v)) return "—";
    var t = v.toFixed(d == null ? 1 : d);
    if (Number(t) === 0) return t.replace("-", "") + (unit || "");
    return (v > 0 ? "+" : "") + t + (unit || "");
  };
  var pctPts = function (v, d) { return signed(v, "%", d == null ? 1 : d); };
  var ord = function (n) {
    if (!isNum(n)) return "—";
    n = Math.round(n);
    var s = ["th", "st", "nd", "rd"], v = n % 100;
    return n + (s[(v - 20) % 10] || s[v] || s[0]);
  };
  var usd = function (v) {
    if (!isNum(v)) return "—";
    if (v < 0) return "−" + usd(-v);
    var a = Math.abs(v);
    if (a >= 1e12) return "$" + (v / 1e12).toFixed(2) + "T";
    if (a >= 1e9) return "$" + (v / 1e9).toFixed(2) + "B";
    if (a >= 1e6) return "$" + (v / 1e6).toFixed(1) + "M";
    if (a >= 1000) return "$" + Math.round(v).toLocaleString("en-US");
    if (a >= 1) return "$" + v.toFixed(2);
    if (a >= 0.01) return "$" + v.toFixed(4);
    return "$" + v.toPrecision(3);
  };
  var tokens = function (v) {
    if (!isNum(v)) return "—";
    if (Math.abs(v) >= 1e9) return (v / 1e9).toFixed(2) + "B";
    if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + "M";
    return num(v);
  };
  var when = function (v) {
    if (!v) return "—";
    var d = new Date(v);
    if (isNaN(d.valueOf())) return esc(v);
    var dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(String(v));
    return new Intl.DateTimeFormat("en-US", dateOnly
      ? { timeZone: "UTC", month: "short", day: "numeric", year: "numeric" }
      : { timeZone: "America/Chicago", month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short" }
    ).format(d);
  };
  var chip = function (text, tone) { return '<span class="fi-chip fi-chip--' + esc(tone || "neutral") + '">' + esc(text) + "</span>"; };
  var emilySnapshot = function () {
    if (root && root.EMILY_LIVE) return root.EMILY_LIVE;
    if (typeof globalThis !== "undefined" && globalThis.EMILY_LIVE) return globalThis.EMILY_LIVE;
    return null;
  };
  var observationDate = function (row) {
    return (row && (row.observation_date || row.date || row.latest_date)) || "";
  };
  var staleBadge = function (row) {
    if (!row || !row.stale) return "";
    return ' <span class="emily-stale-badge">stale — last observed ' + esc(observationDate(row) || "unknown") + " (FRED outage)</span>";
  };
  var emilyStaleInputs = function (emily) {
    if (!emily) return [];
    var items = [];
    var macro = emily.macro || {};
    var labels = { vix: "VIX", ten_year: "US 10-year yield", hy: "High-yield spread", oil: "WTI oil", dollar: "Broad dollar", sp500: "S&P 500", nasdaq: "Nasdaq" };
    Object.keys(macro).forEach(function (key) {
      var row = macro[key];
      if (row && row.stale) items.push({ name: labels[key] || key, date: observationDate(row), row: row });
    });
    if (emily.consumer && emily.consumer.stale) items.push({ name: "Consumer exhaustion", date: observationDate(emily.consumer), row: emily.consumer });
    if (emily.equity_rates && emily.equity_rates.stale) items.push({ name: "Equity–rates divergence", date: observationDate(emily.equity_rates), row: emily.equity_rates });
    return items;
  };
  var emilyStaleNotice = function (emily) {
    var items = emilyStaleInputs(emily);
    if (!items.length) return "";
    return '<div class="note emily-stale-notice" role="status"><strong>Some macro inputs are stale.</strong> FRED did not refresh, so Emily is carrying the last verified print. ' +
      items.map(function (item) { return esc(item.name) + " last observed " + esc(item.date || "unknown"); }).join(" · ") + ".</div>";
  };
  var emilyMacroRow = function (emily, key) {
    return emily && emily.macro ? emily.macro[key] : null;
  };
  var freshTone = { fresh: "good", delayed: "watch", stale: "risk", missing: "risk", unknown_time: "watch", static: "neutral", future_dated: "risk" };
  var sevTone = { high: "risk", medium: "watch", low: "neutral", info: "neutral" };
  var statusTone = function (s) {
    if (!s) return "neutral";
    if (/^functional/.test(s) || s === "observed") return "good";
    if (/unavailable/.test(s)) return "neutral";
    if (/waiting|skipped|not_fetched|inputs_missing|preview/.test(s)) return "watch";
    return "risk";
  };
  var table = function (head, rows, cls) {
    return '<div class="emily-table-wrap"><table class="emily-table ' + (cls || "") + '"><thead><tr>' +
      head.map(function (h) { return "<th>" + esc(h) + "</th>"; }).join("") + "</tr></thead><tbody>" +
      (rows.length ? rows.join("") : '<tr><td colspan="' + head.length + '">No rows yet.</td></tr>') + "</tbody></table></div>";
  };
  var tr = function (cells) { return "<tr>" + cells.map(function (c) { return "<td>" + c + "</td>"; }).join("") + "</tr>"; };
  var section = function (id, num_, kicker, title, lede, body) {
    return '<section class="emily-section fi-section" id="' + id + '" aria-labelledby="' + id + '-title">' +
      '<div class="chart-section-head emily-section-head"><div><span>' + esc(num_ + " · " + kicker) + '</span><h2 id="' + id + '-title">' +
      esc(title) + "</h2></div><p>" + esc(lede) + "</p></div>" + body + "</section>";
  };
  var panel = function (kicker, title, body, wide) {
    return '<article class="emily-panel' + (wide ? " emily-panel--wide" : "") + '"><div class="feed-kicker">' + esc(kicker) + "</div>" +
      (title ? "<h2>" + esc(title) + "</h2>" : "") + body + "</article>";
  };
  var waiting = function (obj, what) {
    return '<p class="fi-waiting">' + esc(what) + ": " + esc((obj && obj.reason) || "not available in this build") + ".</p>";
  };
  var meter = function (label, score, note, tone) {
    var w = isNum(score) ? Math.max(0, Math.min(100, score)) : 0;
    return '<article class="emily-stat"><span class="emily-stat-label">' + esc(label) + '</span><strong class="emily-score">' +
      (isNum(score) ? esc(score) + " / 100" : "Withheld") + '</strong><span class="emily-stat-note">' + esc(note) +
      '</span><div class="emily-meter emily-meter--' + esc(tone) + '" aria-label="' + esc(label + " " + (isNum(score) ? score : "withheld") + " out of 100") +
      '"><span style="width:' + w + '%"></span></div></article>';
  };
  var band = function (s) { return !isNum(s) ? "neutral" : s >= 80 ? "red" : s >= 60 ? "orange" : s >= 40 ? "amber" : s >= 20 ? "yellow" : "green"; };

  // ------------------------------------------------------------------ charts (inline SVG)
  function cycleChart(cycle) {
    var cycles = (cycle && cycle.cycles) || [];
    if (!cycles.length) return "";
    var maxDay = Math.max(450, Math.max.apply(null, cycles.map(function (c) { return c.path.length ? c.path[c.path.length - 1][0] : 0; })));
    var W = 640, H = 280, L = 44, R = 12, T = 12, B = 30;
    var x = function (d) { return L + (d / maxDay) * (W - L - R); };
    var y = function (p) { return T + (-p / 100) * (H - T - B); };
    var grid = [0, -25, -50, -75, -100].map(function (p) {
      return '<line x1="' + L + '" x2="' + (W - R) + '" y1="' + y(p) + '" y2="' + y(p) + '" class="fi-grid"/><text x="' + (L - 6) + '" y="' + (y(p) + 4) + '" class="fi-axis" text-anchor="end">' + p + "%</text>";
    }).join("");
    var xt = [0, 100, 200, 300, 400, 500, 600].filter(function (d) { return d <= maxDay; }).map(function (d) {
      return '<text x="' + x(d) + '" y="' + (H - 10) + '" class="fi-axis" text-anchor="middle">' + d + "d</text>";
    }).join("");
    var lines = cycles.map(function (c, i) {
      var pts = c.path.map(function (p) { return x(p[0]).toFixed(1) + "," + y(p[1]).toFixed(1); }).join(" ");
      return '<polyline points="' + pts + '" class="fi-line ' + (c.open ? "fi-line--current" : "fi-line--past fi-line--" + i) + '"/>';
    }).join("");
    var legend = cycles.map(function (c, i) {
      return '<span class="fi-legend-item"><i class="' + (c.open ? "fi-swatch--current" : "fi-swatch--" + i) + '"></i>' + esc(c.label + (c.open ? " (open)" : "")) + "</span>";
    }).join("");
    return '<figure class="fi-chart"><svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="Drawdown from each cycle peak by days since the peak">' +
      grid + xt + lines + '</svg><figcaption><div class="fi-legend">' + legend + "</div>Drawdown from each cycle's closing high, by days since that high. Daily closes, Coin Metrics.</figcaption></figure>";
  }

  function reliabilityChart(bins, label) {
    var total = (bins || []).reduce(function (a, b) { return a + (b.n || 0); }, 0);
    if (!total) return '<p class="fi-waiting">' + esc(label) + ": no resolved forecasts yet, so there is nothing to plot.</p>";
    var W = 320, H = 300, L = 40, R = 12, T = 12, B = 34;
    var x = function (p) { return L + p * (W - L - R); };
    var y = function (p) { return T + (1 - p) * (H - T - B); };
    var maxN = Math.max.apply(null, bins.map(function (b) { return b.n || 0; }));
    var pts = bins.filter(function (b) { return b.n; }).map(function (b) {
      var ci = b.ci95 ? '<line x1="' + x(b.mean_p) + '" x2="' + x(b.mean_p) + '" y1="' + y(b.ci95[0]) + '" y2="' + y(b.ci95[1]) + '" class="fi-ci"/>' : "";
      var r = 3 + 6 * Math.sqrt(b.n / maxN);
      return ci + '<circle cx="' + x(b.mean_p) + '" cy="' + y(b.observed) + '" r="' + r.toFixed(1) + '" class="fi-dot"><title>' +
        esc("Forecast " + pct(b.mean_p) + " · observed " + pct(b.observed) + " · n=" + b.n) + "</title></circle>";
    }).join("");
    var ticks = [0, 0.25, 0.5, 0.75, 1].map(function (p) {
      return '<text x="' + x(p) + '" y="' + (H - 14) + '" class="fi-axis" text-anchor="middle">' + p * 100 + '%</text><text x="' + (L - 6) + '" y="' + (y(p) + 4) + '" class="fi-axis" text-anchor="end">' + p * 100 + "%</text>";
    }).join("");
    return '<figure class="fi-chart fi-chart--square"><svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + esc(label) + ' reliability diagram">' +
      '<line x1="' + x(0) + '" y1="' + y(0) + '" x2="' + x(1) + '" y2="' + y(1) + '" class="fi-diagonal"/>' + ticks + pts +
      '</svg><figcaption>' + esc(label) + ": forecast probability (x) against observed frequency (y). Dot size = number of forecasts; bars = 95% interval. n = " + total + ".</figcaption></figure>";
  }

  // ------------------------------------------------------------------ sections
  function hero(d) {
    var ex = d.executive || {};
    var mode = d.mode === "published" ? chip("Published · recorded in ledger", "good") : chip("Preview · not recorded", "watch");
    return '<nav class="chart-jump-nav emily-jump-nav" aria-label="Forecast Intelligence sections">' +
      ["#fi-exec|Assessment", "#fi-regimes|Regimes", "#fi-crisis|Panic", "#fi-systemic|Systemic risk", "#fi-liquidity|Liquidity", "#fi-cycle|Cycle",
        "#fi-forecasts|Forecasts", "#fi-scenarios|Scenarios", "#fi-crypto|Stress test", "#fi-challenger|Challenger", "#fi-invalidation|Invalidation",
        "#fi-ledger|Record", "#fi-calibration|Calibration", "#fi-sources|Sources"].map(function (s) {
        var p = s.split("|"); return '<a href="' + p[0] + '">' + esc(p[1]) + "</a>";
      }).join("") + '<a href="/emily">← Emily</a></nav>' +
      '<section class="emily-hero" id="fi-top"><div class="thesis-eyebrow">Emily · Forecast Intelligence</div><h1>' + esc(ex.headline) +
      '</h1><p class="lede">An evidence ledger, regime engine and forecast record that scores itself. Every number links to its source; every forecast stays on the record whether it works or not.</p>' +
      '<p class="emily-updated">Built <time datetime="' + esc(d.generated_at) + '">' + when(d.generated_at) + "</time> · Model " + esc(d.model_version) +
      " · Data quality " + esc(ex.data_quality) + " · Confidence " + esc(ex.confidence_grade) + " · " + mode + '</p>' + emilyStaleNotice(emilySnapshot()) + '<div class="note fi-mode-note">' + esc(d.mode_note) + "</div></section>" +
      '<div class="fi-status">' + Object.keys(d.status || {}).map(function (k) {
        return '<span class="fi-status-item"><small>' + esc(k.replace(/_/g, " ")) + "</small>" + chip(d.status[k], statusTone(d.status[k])) + "</span>";
      }).join("") + "</div>";
  }

  function executive(d) {
    var ex = d.executive || {};
    var checks = {};
    (ex.statement_checks || []).forEach(function (s) { checks[s.id] = s; });
    var stmt = function (s) {
      var c = checks[s.id] || {};
      return "<li>" + esc(s.text) + ' <span class="fi-cites">' + (s.cites || []).map(function (id) { return '<a href="#src-' + esc(id.replace(/[^a-z0-9]/gi, "-")) + '">' + esc(id) + "</a>"; }).join(" ") +
        "</span>" + (c.status === "flagged" ? " " + chip("flagged: " + c.problems.join("; "), "risk") : "") + "</li>";
    };
    var body = '<div class="emily-grid">' +
      panel("Verified facts", "What the data shows", "<ul>" + (ex.facts || []).map(stmt).join("") + "</ul>") +
      panel("Interpretation", "What it means, labelled as judgment", "<ul>" + (ex.interpretation || []).map(stmt).join("") + "</ul>") +
      panel("Challenger's contrary evidence", "What cuts the other way", (ex.contrary_evidence || []).length
        ? "<ul>" + ex.contrary_evidence.map(function (t) { return "<li>" + esc(t) + "</li>"; }).join("") + "</ul>" : "<p>None recorded.</p>") +
      panel("Scenarios", "BTC, 90-day bands", (ex.scenario_summary || []).length
        ? "<ul>" + ex.scenario_summary.map(function (t) { return "<li>" + esc(t) + "</li>"; }).join("") + "</ul>" : waiting(d.forecasts && d.forecasts.BTC, "BTC scenarios")) +
      panel("Missing or stale evidence", "What the desk cannot see", (ex.missing_evidence || []).length
        ? "<ul>" + ex.missing_evidence.map(function (m) {
          return "<li><strong>" + esc(m.label) + "</strong> · " + esc(/^unavailable:/.test(m.id) ? "unavailable (no free source)" : m.status) + (m.note ? " — " + esc(m.note) : "") + "</li>";
        }).join("") + "</ul>" : "<p>Nothing missing.</p>", true) +
      "</div>" + '<p class="disclaimer">' + esc(ex.decision_note) + "</p>";
    return section("fi-exec", "01", "CONTROLLER", "Executive market assessment", "Facts, interpretation and missing evidence are kept apart.", body);
  }

  function regimes(d) {
    var r = d.regimes || { markets: {} };
    var cards = ["btc", "equities", "credit"].map(function (k) {
      var m = r.markets[k];
      if (!m) return "";
      var ranked = m.regimes.slice().filter(function (x) { return x.score != null; }).sort(function (a, b) { return b.score - a.score || b.coverage - a.coverage; });
      var bars = ranked.slice(0, 4).map(function (x) {
        return '<div class="fi-bar' + (x.coverage < 0.5 ? " fi-bar--thin" : "") + '"><span class="fi-bar-label">' + esc(x.label) + "</span>" +
          '<span class="fi-bar-track"><i style="width:' + Math.round(x.score * 100) + '%"></i></span><span class="fi-bar-value">' + pct(x.score) +
          " <small>cov " + pct(x.coverage) + "</small></span></div>";
      }).join("");
      var detail = m.regimes.map(function (x) {
        return "<h3>" + esc(x.label) + " · " + pct(x.score) + " · coverage " + pct(x.coverage) + "</h3><ul>" + x.conditions.map(function (c) {
          return "<li>" + chip(c.status, c.status === "met" ? "good" : c.status === "missing" ? "watch" : "neutral") + " " + esc(c.condition) + " <small>(weight " + c.weight + ")</small></li>";
        }).join("") + "</ul>";
      }).join("");
      return '<article class="emily-panel"><div class="feed-kicker">' + esc(m.label) + "</div><h2>" + esc(m.verdict) + "</h2>" +
        '<p class="fi-regime-label">' + chip(m.state, m.state === "clear" ? "good" : m.state === "mixed" ? "watch" : "neutral") +
        (m.in_active_crisis_regime ? " " + chip("active-crisis regime", "risk") : m.in_stress_regime ? " " + chip("stress regime", "watch") : "") + "</p>" +
        bars + '<p class="fi-note">Bar = share of the regime\'s observed evidence that is met. Faded = under 50% coverage, not ranked.</p>' +
        '<details class="fi-details"><summary>All eight regimes and their conditions</summary>' + detail + "</details></article>";
    });
    var body = '<div class="emily-grid fi-grid-3">' + cards.join("") + "</div>" +
      '<div class="note"><strong>System state:</strong> ' + esc(r.system_state) + ". " + esc(r.active_crisis_rule) + "</div>" +
      '<p class="emily-updated">' + esc(r.method) + "</p>";
    return section("fi-regimes", "02", "REGIME DETECTION", "Market regime dashboard", "Bitcoin, equities and credit are assessed separately. Mixed and uncertain are valid answers.", body);
  }

  // Separate market thresholds and independently sourced editorial decisions.
  // This view cannot change Emily scores, issue predictions or write to the ledger.
  function systemicState(d, clock) {
    var pack = d.systemic_monitor || {}, cfg = pack.registry || {};
    var levels = cfg.warning_severe || {}, eq = pack.equity || {};
    var build = Date.parse(d.generated_at), now = clock == null ? Date.now() : clock;
    var records = (d.evidence || {}).records || [];
    function age(day) {
      var t = Date.parse(day);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || !isNum(t) || new Date(t).toISOString().slice(0,10) !== day ||
          !isNum(build) || t > build || t > now || build > now + 300000) return Infinity;
      return Math.floor(now / 86400000) - Math.floor(t / 86400000);
    }
    function reading(id) {
      var r = records.find(function (x) { return x.id === id; }) || {};
      var usable = ["fresh", "delayed"].includes(r.freshness) && r.corroboration !== "conflict";
      return { value: usable ? r.value : null, day: r.observed_at, freshness: r.freshness };
    }
    function signal(label, r, limits, unit, fred) {
      var days = age(r.day);
      var valid = days <= 5 && isNum(r.value) && r.value >= 0 &&
        Array.isArray(limits) && limits.length === 2 && limits.every(isNum) && limits[1] > limits[0];
      var level = !valid ? -1 : r.value >= limits[1] ? 2 : r.value >= limits[0] ? 1 : 0;
      return { label:label, day:r.day, unit:unit, fred:fred, level:level, limits:limits || [],
        value:valid ? r.value : null, delayed:days > 1 || r.freshness === "delayed",
        reason:days > 5 && days !== Infinity ? "Stale" : "Unavailable" };
    }
    var rows = [
      signal("VIX close", reading("fred:VIXCLS"), levels.vix, "", "VIXCLS"),
      signal("US high-yield spread", reading("fred:BAMLH0A0HYM2"), levels.hy_oas_pct, "%", "BAMLH0A0HYM2"),
      signal("S&P 500 drawdown", {day:eq.date, value:eq.drawdown_pct}, levels.sp500_drawdown_pct, "%", "SP500")
    ];
    var usable = rows.filter(function (r) { return r.level >= 0; }).length;
    var rank = Math.max.apply(null, rows.map(function (r) { return r.level; }));
    if (rank <= 0 && usable < 3) rank = -1;
    // The newest review supersedes earlier reviews. Never infer disruption from prices.
    var review = (cfg.reviews || []).slice(-1)[0] || {};
    var docs = (review.sources || []).filter(function (s) {
      return s.publisher && s.title && /^https:\/\//.test(s.url) && age(s.date) <= 7;
    });
    var confirmed = age(review.date) <= 7 && review.status === "confirmed" &&
      review.widespread_impairment === true && review.real_economy_threat === true &&
      review.independent_sources_checked === true && !!review.finding &&
      new Set(docs.map(function (s) { return s.publisher.trim().toLowerCase(); })).size >= 2 &&
      docs.some(function (s) { return s.primary_official === true; });
    var funding = reading("fi:sofr_iorb");
    return {rows:rows, usable:usable, rank:rank, confirmed:confirmed, docs:docs, review:review,
      funding:age(funding.day) <= 5 && isNum(funding.value) ? funding : null,
      label:confirmed ? "Confirmed systemic crisis" : ["Incomplete coverage","Normal","Elevated risk","Severe stress"][rank + 1]};
  }

  function systemicSection(d) {
    var pack = d.systemic_monitor || {}, cfg = pack.registry || {}, state = systemicState(d);
    var tone = state.confirmed || state.rank === 2 ? "risk" : state.rank === 1 ? "watch" : "neutral";
    var status = chip(state.label === "Normal" ? "Normal · market thresholds only" : state.label, tone) + " " + state.usable + "/3 market indicators available";
    var rows = state.rows.map(function (r) {
      var v = r.level < 0 ? esc(r.reason) : num(r.value, 2) + r.unit;
      var date = r.day ? when(r.day) + (r.level >= 0 && r.delayed ? " · delayed" : "") : "No date";
      return tr(['<a href="https://fred.stlouisfed.org/series/' + r.fred + '">' + esc(r.label) + '</a>',
        v + "<small>" + date + "</small>", r.limits.length ? num(r.limits[0]) + r.unit : "—",
        r.limits.length ? num(r.limits[1]) + r.unit : "—",
        chip(["Unknown","Below warning","Warning","Severe"][r.level+1], ["neutral","neutral","watch","risk"][r.level+1])]);
    });
    var verdict = state.confirmed ? '<p>' + when(state.review.date) + " · " + esc(state.review.finding) + '</p><ul>' +
      state.docs.map(function (s) { return '<li><a href="' + esc(s.url) + '">' + esc(s.publisher) + " · " + esc(s.title) + '</a> · ' + when(s.date) + '</li>'; }).join("") + '</ul>' :
      '<p><strong>Systemic crisis unconfirmed.</strong> Market readings alone cannot establish a breakdown in essential financial services.</p>';
    var criteria = '<details class="fi-details"><summary>How the monitor classifies stress</summary>' +
      '<p>The highest threshold reached sets the market reading. Normal requires three usable readings below warning. Missing, conflicting or stale readings cannot count as normal. Daily observations expire after five calendar days.</p>' +
      '<p>Confirmation requires a dated editorial review showing widespread disruption in lending, funding or payments and a serious threat to households or businesses. Two independent authoritative sources must support it, including one primary official source. Reviews and sources expire after seven days.</p>' +
      '<p>These are desk thresholds. They do not change the Panic Meter, market regimes or forecast scores. <a href="https://www.fsb.org/uploads/r_091107c.pdf">FSB, IMF and BIS guidance on systemic risk</a></p></details>';
    var screens = panel("Market thresholds · " + when(d.generated_at), "Market stress", '<p>' + status + '</p>' +
      table(["Market","Reading","Warning","Severe","Signal"],rows,"emily-table--compact") +
      '<p class="fi-note">Drawdown measures the decline from the highest close in 252 sessions.' +
      (state.rows[2].level >= 0 ? " S&P 500 close " + num(pack.equity.close,2) + " · high " + num(pack.equity.peak,2) + " on " + when(pack.equity.peak_date) + "." : "") + '</p>' + verdict + criteria,true);
    var channels = (cfg.channels || []).map(function (r) {
      return tr(["<strong>" + esc(r[0]) + "</strong>",esc(r[1]), /^https:\/\//.test(r[3]) ? '<a href="' + esc(r[3]) + '">' + esc(r[2]) + '</a>' : "—"]);
    });
    var checks = panel("Evidence review", "Can borrowers still get credit?",
      '<p>These checks require source review. A single bank failure or routine Fed operation cannot establish a systemic crisis.</p>' +
      table(["Channel","What to verify","Source"],channels,"emily-table--compact") +
      '<p class="fi-note">Secured overnight funding rate minus interest on reserve balances (SOFR − IORB) · ' +
      (state.funding ? signed(state.funding.value," bp",1) + " on " + when(state.funding.day) : "Unavailable") +
      '. This spread is one funding indicator.</p>',true);
    var stress = (cfg.scenarios || []).map(function (s) {
      return tr([esc(s.label),"$" + num(s.btc[0]) + "–$" + num(s.btc[1]),s.pengu ?
        "$" + num(s.pengu[0],6) + "–$" + num(s.pengu[1],6) : "Below $" + num(s.pengu_below,6)]);
    });
    var scenarios = panel("Conditional scenarios · " + (cfg.id || "Unavailable"), "Q1 2027 downside scenarios",
      '<p>For stress testing only. A price crossing cannot trigger a crisis classification. These ranges carry no assigned odds and stay outside the scored ledger.</p>' +
      table(["Scenario","BTC · USD","PENGU · USD"],stress,"emily-table--compact") +
      '<p class="fi-note">Recorded ' + when(cfg.registered) + ' · Window ' + when(cfg.window_start) + ' – ' + when(cfg.window_end) + '</p>',true);
    return section("fi-systemic","03B","CREDIT AND FUNDING","Systemic Crisis Monitor",
      "Are losses spreading into the credit and payment systems that households and businesses rely on?",
      '<div class="emily-grid">' + screens + checks + scenarios + '</div>');
  }

  function crisis(d) {
    var l = (d.liquidity || {}).vulnerability_vs_active || {};
    var v = l.vulnerability || {}, a = l.active || {};
    var body = '<div class="emily-grid">' +
      panel("Vulnerability · structure", "Could a shock travel?", '<div class="fi-meters">' +
        meter("Emily panic vulnerability", v.emily_vulnerability, "Emily's daily meter", band(v.emily_vulnerability)) +
        meter("Liquidity tightness", v.liquidity_tightness, "Net liquidity, funding, yields, dollar, stablecoins", band(v.liquidity_tightness)) +
        meter("Credit stress level", v.credit_level, "HY and CCC spread levels", band(v.credit_level)) + "</div>") +
      panel("Active panic · realized stress", "Is a shock travelling now?", '<div class="fi-meters">' +
        meter("Emily active panic", a.emily_active_panic, "Emily's daily meter", band(a.emily_active_panic)) +
        meter("Credit and funding velocity", a.credit_funding_velocity, "Spread widening, VIX, SOFR–IORB, yen", band(a.credit_funding_velocity)) + "</div>") +
      "</div>" + '<div class="note"><strong>' + esc(l.state) + ".</strong> " + esc(l.rule) + " " + esc((d.liquidity || {}).threshold_note) + "</div>";
    return section("fi-crisis", "03", "VULNERABILITY VS ACTIVE PANIC", "Crisis vulnerability versus active panic", "Structure that could carry a shock is not the same as a shock in progress.", body);
  }

  function liquidityTable(d) {
    var ind = (d.liquidity || {}).indicators || [];
    var fmt = function (i) {
      if (!isNum(i.latest)) return "—";
      if (i.unit === "USD") return usd(i.latest);
      if (i.unit === "USD bn") return "$" + num(i.latest) + "B";
      if (i.unit === "USD m") return "$" + num(i.latest, 1) + "M";
      if (i.unit === "%") return i.latest.toFixed(2) + "%";
      if (i.unit === "bp") return signed(i.latest, " bp", 1);
      return num(i.latest, 2);
    };
    var rows = ind.map(function (i) {
      var cu = i.change_unit === "same unit as level" ? i.unit : i.change_unit;
      var changeText = !isNum(i.change) ? "—" :
        cu === "%" && i.change_unit === "%" ? signed(i.change, "%", 2) :
        cu === "% (7d)" ? signed(i.change, "% (7d)", 2) :
        cu === "bp" ? signed(i.change, " bp", 0) :
        cu === "%" ? signed(i.change * 100, " bp", 0) :
        cu === "USD bn" ? signed(i.change, " bn", 1) : signed(i.change, "", 2);
      var change = changeText + (isNum(i.change) && i.change_window_obs ? " <small>(" + i.change_window_obs + " obs)</small>" : "");
      var status = i.status === "unavailable" ? chip("unavailable", "neutral") : chip(i.status, statusTone(i.status));
      return tr(["<strong>" + esc(i.label) + "</strong>" + (i.reason ? "<small>" + esc(i.reason) + "</small>" : i.note ? "<small>" + esc(i.note) + "</small>" : ""),
        fmt(i), change, ord(i.percentile_1y), when(i.date),
        esc(i.source || "—") + (i.series ? ' <a href="' + esc(i.url) + '">' + esc(i.series) + "</a>" : ""), status]);
    });
    var scores = (d.liquidity || {}).scores || {};
    var comp = Object.keys(scores).map(function (k) {
      var s = scores[k];
      return "<h3>" + esc(s.name) + ": " + (isNum(s.score) ? s.score + " / 100" : "withheld (" + esc(s.withheld_reason) + ")") + " · coverage " + pct(s.coverage) + "</h3>" +
        table(["Component", "Evidence", "Risk", "Weight"], s.components.map(function (c) {
          var evidence = esc(c.evidence);
          if (/Emily/i.test(c.name || "") && /dollar/i.test(c.name || "")) evidence += staleBadge(emilyMacroRow(emilySnapshot(), "dollar"));
          return tr([esc(c.name), evidence, isNum(c.risk) ? c.risk + "/100" : chip("missing", "watch"), esc(c.weight)]);
        }), "emily-table--compact");
    }).join("");
    var body = table(["Indicator", "Latest", "Change", "1y pct", "As of", "Source", "Status"], rows, "fi-liq-table") +
      '<details class="emily-panel emily-panel--wide emily-disclosure"><summary><span><small>Score construction</small><strong>How the liquidity and credit indices are built</strong></span><span class="emily-disclosure-status">Indices, not probabilities</span></summary><div class="emily-disclosure-body">' + comp + "</div></details>";
    return section("fi-liquidity", "04", "LIQUIDITY & CREDIT", "Global liquidity and credit dashboard", "Units, sources, lags and gaps are shown for every indicator.", body);
  }

  function cycleSection(d) {
    var c = d.cycle || {}, t = d.technicals || {};
    if (!c.available) return section("fi-cycle", "05", "BTC CYCLE", "BTC cycle analysis", "Computed from the full daily history.", waiting(c, "Cycle analysis"));
    var cur = c.current || {}, st = c.stats || {};
    var past = (c.cycles || []).filter(function (x) { return !x.open; }).map(function (x) {
      var rallies = (x.relief_rallies || []).filter(function (r) { return r.complete; });
      return tr([esc(x.label), when(x.peak_date) + "<small>" + usd(x.peak) + "</small>", when(x.trough_date) + "<small>" + usd(x.trough) + "</small>",
        esc(x.drawdown_pct) + "%", esc(x.days_peak_to_trough), esc(rallies.length) + (rallies.length ? " <small>max +" + Math.round(Math.max.apply(null, rallies.map(function (r) { return r.gain * 100; }))) + "%</small>" : "")]);
    });
    var analogs = (cur.analog_trough_levels || []).map(function (a) {
      return tr([esc(a.cycle), esc(a.drawdown_pct) + "%", usd(a.level), a.already_breached ? chip("breached", "risk") : chip("not reached", "neutral")]);
    });
    var timing = (cur.analog_timing_windows || []).map(function (a) {
      return tr([esc(a.cycle), esc(a.days) + " days", when(a.date), a.passed ? chip("passed without a confirmed trough", "watch") : chip("ahead", "neutral")]);
    });
    var curRallies = (((c.cycles || []).filter(function (x) { return x.open; })[0] || {}).relief_rallies || []).map(function (r) {
      return tr([when(r.start_date) + "<small>" + usd(r.start) + "</small>", when(r.end_date) + "<small>" + usd(r.end) + "</small>", pctPts(r.gain * 100), esc(r.days) + " d", r.complete ? "complete" : chip("in progress", "watch")]);
    });
    var m = t.macd || {};
    var tech = t.available ? table(["Measure", "Value", "Read"], [
      tr(["Close", usd(t.price), "As of " + when(t.as_of)]),
      tr(["50-day / 200-day average", usd(t.sma50) + " / " + usd(t.sma200), "Price " + pctPts(t.price_vs_sma200_pct) + " vs 200-day; 200-day slope " + pctPts(t.sma200_slope_20d_pct, 2) + " over 20 days"]),
      tr(["200-week average", usd(t.sma200w), "Long-cycle reference"]),
      tr(["RSI(14)", num(t.rsi14, 1), isNum(t.rsi14) ? (t.rsi14 <= 30 ? "oversold" : t.rsi14 >= 70 ? "overbought" : "neutral band") : "—"]),
      tr(["MACD (12, 26, 9)", num(m.line, 0) + " / signal " + num(m.signal, 0), isNum(m.histogram) ? (m.histogram > 0 ? "histogram positive" : "histogram negative") + (isNum(m.histogram_prev) ? (Math.abs(m.histogram) < Math.abs(m.histogram_prev) ? ", narrowing" : ", widening") : "") : "—"]),
      tr(["Realized volatility 30 / 90 / 365 d", pct(t.vol30) + " / " + pct(t.vol90) + " / " + pct(t.vol365), "annualized"]),
      tr(["Momentum 7 / 30 / 90 d", pctPts(t.momentum_7d_pct) + " / " + pctPts(t.momentum_30d_pct) + " / " + pctPts(t.momentum_90d_pct), "Rebound from 90-day low " + pctPts(t.rebound_from_90d_low_pct)]),
      tr(["Volume divergence", esc((d.volume || {}).read || (d.volume || {}).reason), isNum((d.volume || {}).volume_20d_vs_90d) ? "20-day vs 90-day volume " + num(d.volume.volume_20d_vs_90d, 2) + "×" : "CoinGecko daily volume"]),
      tr(["Liquidation heatmaps, LTH/STH supply", chip("unavailable", "neutral"), "Paid data (CoinGlass, Glassnode). Aggregate liquidations and MVRV are used instead."])
    ]) : waiting(t, "Technical state");
    var corr = table(["BTC vs", "30-day", "90-day", "Basis"], (d.correlations || []).map(function (r) {
      return tr([esc(r.label), num(r.corr_30, 2) + " <small>n=" + r.n_30 + "</small>", num(r.corr_90, 2) + " <small>n=" + r.n_90 + "</small>", esc(r.basis)]);
    }), "emily-table--compact");
    var crises = table(["Episode", "Window", "BTC", "S&P 500", "HY OAS", "VIX"], (d.crises || []).map(function (w) {
      var mv = w.moves || {};
      var f = function (x) { return x ? (x.change_pct != null ? pctPts(x.change_pct) + " <small>max DD " + x.max_drawdown_pct + "%</small>" : signed(x.change, "", 2) + " <small>peak " + x.peak + "</small>") : "—"; };
      return tr(["<strong>" + esc(w.name) + "</strong><small>" + esc(w.basis) + "</small>", esc(w.start) + " → " + esc(w.end), f(mv.btc), f(mv.sp500), f(mv.hy_oas), f(mv.vix)]);
    }), "emily-table--compact");
    var body = '<div class="emily-grid">' +
      panel("Current cycle", "Where this cycle stands", "<ul>" +
        "<li>Closing high " + usd(cur.peak) + " on " + when(cur.peak_date) + "; " + esc(cur.days_since_peak) + " days ago.</li>" +
        "<li>Close " + usd(cur.price) + " (" + esc(cur.drawdown_pct) + "%); deepest close so far " + usd(cur.low_so_far) + " (" + esc(cur.max_drawdown_pct) + "%) on " + when(cur.low_so_far_date) + ".</li>" +
        "<li>Depth: " + esc(cur.depth_vs_history) + ".</li><li>Timing: " + esc(cur.timing_vs_history) + ".</li></ul>" +
        '<p class="emily-updated">' + esc(c.sample_warning) + "</p>") +
      panel("Prior cycles", "Completed cycle bears", table(["Cycle", "Peak", "Trough", "Drawdown", "Days", "Relief rallies ≥20%"], past, "emily-table--compact") +
        '<p class="emily-updated">' + esc(c.rule) + "</p>") +
      panel("Drawdown paths", "Peak-to-trough paths compared", cycleChart(c), true) +
      panel("Depth analogs", "If this cycle matched a prior depth", table(["Cycle", "Depth", "Level", "Status"], analogs, "emily-table--compact") + "<p>Descriptive markers, not floors.</p>") +
      panel("Timing analogs", "If this cycle matched a prior duration", table(["Cycle", "Peak to trough", "Equivalent date", "Status"], timing, "emily-table--compact") + "<p>A passed window is evidence that the calendar analog failed, not that a bottom is due.</p>") +
      panel("Bear-market relief rallies", "Rallies inside this bear", table(["From", "To", "Gain", "Length", "Status"], curRallies, "emily-table--compact") +
        ((st.relief_rallies || {}).count ? "<p>Completed bears held " + esc(st.relief_rallies.count) + " rallies of 20% or more; median gain " + pctPts(st.relief_rallies.median_gain_pct, 0) + ", largest " + pctPts(st.relief_rallies.max_gain_pct, 0) + ", median length " + esc(st.relief_rallies.median_days) + " days.</p>"
          : "<p>No completed bear in the data held a rally of 20% or more by this rule.</p>")) +
      panel("Technical state", "Trend, momentum and volume", tech) +
      panel("Cross-asset correlation", "Is BTC trading with other markets?", corr) +
      panel("Historical stress episodes", "How past crises moved these markets", crises + '<p class="emily-updated">Computed from stored series. FRED carries roughly ten years of S&amp;P 500 history, so earlier crises such as 2008 are not measured here.</p>', true) +
      "</div>";
    return section("fi-cycle", "05", "BTC CYCLE", "BTC cycle analysis", "History describes; it does not schedule.", body);
  }

  function forecastBlock(f, asset) {
    if (!f || !f.available) return panel(asset, asset + " forecasts", waiting(f, asset + " forecasts"), true);
    var events = (f.events || []).map(function (e) {
      var an = e.challenger_analog;
      return tr([esc((e.direction === "below" ? "Close ≤ " : "Close ≥ ") + usd(e.level)) + "<small>" + pctPts((e.level_ratio - 1) * 100, 0) + " from " + usd(f.spot) + "</small>",
        esc(e.horizon_days) + " days", "<strong>" + pct(e.probability) + "</strong>", pct(e.p_ln), pct(e.p_fhs), pct(e.reference_probability),
        an ? pct(an.probability) + (an.material_disagreement ? " " + chip("disagrees", "watch") : "") + "<small>" + an.episodes + " episodes</small>" : "—"]);
    });
    var ranges = ["30", "90"].map(function (h) {
      var q = ((f.ranges || {})[h] || {}).ensemble || {};
      return tr([esc(h) + " days", usd(q["0.01"]), usd(q["0.05"]), usd(q["0.25"]), "<strong>" + usd(q["0.5"]) + "</strong>", usd(q["0.75"]), usd(q["0.95"])]);
    });
    var timing = (f.timing || []).map(function (t) {
      var p = [t.ln && t.ln.probability, t.fhs && t.fhs.probability].filter(isNum);
      return tr([esc((t.direction === "below" ? "First close ≤ " : "First close ≥ ") + usd(t.level)), p.length ? pct(p.reduce(function (a, b) { return a + b; }, 0) / p.length) : "—",
        isNum(t.median_days) ? num(t.median_days) + " days" : "—", t.window_days ? num(t.window_days[0]) + "–" + num(t.window_days[1]) + " days" : "—"]);
    });
    return panel(asset + " · as of " + when(f.as_of), asset + " price and timing", "<p>Reference " + usd(f.spot) + " (" + esc(f.price_source) + "). Blended volatility " + pct(f.sigma_annualized_blended) +
      " annualized. FHS windows: " + esc((f.fhs_windows || {})["30"]) + " (30 d) / " + esc((f.fhs_windows || {})["90"]) + " (90 d).</p>" +
      "<h3>Event probabilities</h3>" + table(["Event (daily close)", "Window", "Published", "FI-LN-1", "FI-FHS-1", "History base rate", "Challenger analog"], events, "emily-table--compact") +
      "<h3>Price ranges (ensemble quantiles)</h3>" + table(["Horizon", "1%", "5%", "25%", "Median", "75%", "95%"], ranges, "emily-table--compact") +
      "<h3>Timing</h3>" + table(["Event within 90 days", "Probability", "Median wait", "Middle half"], timing, "emily-table--compact") +
      '<p class="emily-updated">Probabilities are model-implied and uncalibrated. Timing windows are conditional on the event happening. ' +
      ((f.monotonicity_adjustments || []).length ? "Consistency adjustments: " + esc(f.monotonicity_adjustments.length) + "." : "No consistency adjustments were needed.") + "</p>", true);
  }

  function forecasts(d) {
    var fc = d.forecasts || {};
    var assumptions = "<ul>" + (d.assumptions || []).map(function (a) { return "<li>" + esc(a.text) + " <small>(" + esc(a.basis) + ")</small></li>"; }).join("") + "</ul>";
    var models = (fc.BTC && fc.BTC.models) ? "<ul>" + Object.keys(fc.BTC.models).map(function (k) { return "<li><strong>" + esc(k) + ":</strong> " + esc(fc.BTC.models[k]) + "</li>"; }).join("") + "</ul>" : "";
    var body = '<div class="emily-grid">' + forecastBlock(fc.BTC, "BTC") + forecastBlock(fc.PENGU, "PENGU") +
      panel("Models", "How the numbers are made", models) + panel("Assumptions", "What the models take for granted", assumptions) + "</div>";
    return section("fi-forecasts", "06", "PRICE & TIMING", "Price and timing forecasts", "Two model families, one published average, and the Challenger's alternative beside it.", body);
  }

  function scenarios(d) {
    var s = d.scenarios || [];
    if (!s.length) return section("fi-scenarios", "07", "SCENARIOS", "BTC scenarios", "", waiting(d.forecasts && d.forecasts.BTC, "Scenarios"));
    var tone = { bullish: "good", base: "neutral", bearish: "watch", severe_stress: "risk", extreme_tail: "risk" };
    var cards = s.map(function (x) {
      return '<article class="emily-panel fi-scenario fi-scenario--' + esc(x.id) + '"><div class="feed-kicker">' + chip(x.label, tone[x.id]) + " · " + esc(x.horizon_days) + " days</div><h2>" +
        (isNum(x.low) ? usd(x.low) + " – " + usd(x.high) : "Below " + usd(x.high)) + "</h2><p><strong>" + pct(x.model_mass) + "</strong> " + esc(x.weight_kind) + ". " + esc(x.band_rule) + "</p>" +
        "<h3>Evidence</h3><ul>" + x.evidence.map(function (e) { return "<li>" + esc(e) + "</li>"; }).join("") + "</ul><h3>Invalidated if</h3><ul>" +
        x.invalidation.map(function (e) { return "<li>" + esc(e) + "</li>"; }).join("") + "</ul></article>";
    }).join("");
    return section("fi-scenarios", "07", "SCENARIOS", "Base, bullish, bearish, severe stress and extreme tail", "Each band has a price range, time window, weight, evidence and invalidation.", '<div class="emily-grid">' + cards + "</div>");
  }

  function crypto(d) {
    var c = d.crypto || {}, a = (c.assets || {}).PENGU || {};
    var v = a.valuation || {}, p = a.stress_params || {}, m = a.stress_matrix;
    var un = v.unlocks || {};
    var val = table(["Measure", "Value", "Note"], [
      tr(["Price", usd(v.price), when(v.price_as_of)]),
      tr(["Circulating / total / max supply", tokens(v.circulating_supply) + " / " + tokens(v.total_supply) + " / " + tokens(v.max_supply), "CoinGecko"]),
      tr(["Market cap / FDV", usd(v.market_cap) + " / " + usd(v.fdv), "Market cap ÷ FDV " + pct(v.mcap_to_fdv)]),
      tr(["Spot volume (24h)", usd(v.spot_volume_24h), "Volume ÷ market cap " + pct(v.volume_to_mcap, 1)]),
      tr(["From all-time high", pctPts(v.from_ath_pct), "ATH " + usd(v.ath) + " on " + when(v.ath_date)]),
      tr(["Locked team + company supply", tokens((un.total || {}).locked), esc(un.basis)]),
      tr(["Unlocks, next 30 / 90 / 365 days", tokens((un.total || {}).next_30d) + " / " + tokens((un.total || {}).next_90d) + " / " + tokens((un.total || {}).next_365d),
        "Next 90 days ≈ " + usd(v.unlock_value_next_90d) + " at today's price · " + (isNum(v.unlock_next_90d_pct_of_circulating) ? v.unlock_next_90d_pct_of_circulating.toFixed(2) + "% of circulating" : "—") +
        (isNum(v.unlock_next_90d_days_of_volume) ? " · " + v.unlock_next_90d_days_of_volume.toFixed(1) + " days of volume" : "")]),
      tr(["Largest token accounts", v.holder_concentration ? "Top 1 " + pct(v.holder_concentration.top1_share, 1) + " · top 10 " + pct(v.holder_concentration.top10_share, 1) + " · top 20 " + pct(v.holder_concentration.top20_share, 1) : chip("unavailable", "neutral"),
        esc(v.holder_concentration ? v.holder_concentration.caveat : (v.unavailable || {}).holder_concentration)]),
      tr(["Order-book depth ±2% (OKX)", v.order_book ? usd(v.order_book.bid_depth_2pct_usd) + " bid / " + usd(v.order_book.ask_depth_2pct_usd) + " ask" : chip("unavailable", "neutral"),
        esc(v.order_book ? v.order_book.note + " Single venue." : (v.unavailable || {}).order_book_depth)]),
      tr(["Exchange reserves", chip("unavailable", "neutral"), esc((v.unavailable || {}).exchange_reserves)]),
      tr(["Ecosystem revenue", chip("unavailable", "neutral"), esc((v.unavailable || {}).ecosystem_revenue)]),
      tr(["Deepest drawdown in stored history", isNum((v.max_drawdown_in_history || {}).max_drawdown_pct) ? v.max_drawdown_in_history.max_drawdown_pct.toFixed(1) + "%" : "—", "Daily closes, CoinGecko (up to 365 days)"]),
      tr(["Relative to BTC (30 / 90 / 365 d)", ["30d", "90d", "365d"].map(function (k) { var r = (v.relative_to_btc || {})[k]; return r ? pctPts(r.relative_pct, 0) : "—"; }).join(" / "), "Asset return ÷ BTC return − 1"])
    ].concat(v.unlock_conflict ? [tr(["Supply check", chip("conflict", "risk"), esc(v.unlock_conflict)])] : []), "emily-table--compact");
    var comps = table(["Coin", "Market cap", "FDV", "MC ÷ FDV", "Vol ÷ MC", "From ATH", "1y"], (v.comparables || []).map(function (x) {
      return tr([esc(x.symbol), usd(x.market_cap), usd(x.fdv), pct(x.mcap_to_fdv), pct(x.volume_to_mcap, 1), pctPts(x.from_ath_pct, 0), pctPts(x.change_1y_pct, 0)]);
    }), "emily-table--compact") + '<p class="emily-updated">' + esc(v.comparables_caveat) + "</p>";
    var conds = c.conditions || {};
    var matrix = m ? table(["BTC level", "P(BTC reaches level ≤90d)"].concat(Object.keys(conds).map(function (k) { return conds[k].label; })), m.rows.map(function (r) {
      return tr(["<strong>" + usd(r.btc_level) + "</strong><small>" + pctPts(r.btc_change_pct, 0) + "</small>", r.is_reference ? "≈ today" : isNum(r.btc_reach_probability_90d) ? pct(r.btc_reach_probability_90d) : "—"]
        .concat(Object.keys(conds).map(function (k) { var cell = r.cells[k]; return usd(cell.low) + " – " + usd(cell.high); })));
    }), "fi-matrix") + '<p class="emily-updated">' + esc(m.reading) + " Reference: PENGU " + usd(m.reference.asset_price) + ", BTC " + usd(m.reference.btc_price) + " on " + when(m.reference.date) + ". The probability column is unconditional and about BTC only; the cells are conditional ranges.</p>" : waiting(p, "Stress matrix");
    var calc = (m && p.available) ? '<form class="fi-calc" data-fi-calc onsubmit="return false"><label>BTC price (USD)<input type="number" min="1" step="any" name="btc" value="' + Math.round(m.reference.btc_price) + '"></label>' +
      '<label>Liquidity condition<select name="cond">' + Object.keys(conds).map(function (k) { return '<option value="' + esc(k) + '">' + esc(conds[k].label) + "</option>"; }).join("") + "</select></label>" +
      '<output class="fi-calc-out" aria-live="polite"></output></form><p class="emily-updated">' + esc(p.method) + " Beta range on down days: " + p.beta_down.map(function (b) { return num(b, 2); }).join(" / ") +
      " (25th / median / 75th). Up days: " + p.beta_up.map(function (b) { return num(b, 2); }).join(" / ") + ". " + esc(p.matched_days) + " matched days.</p>" : "";
    var hyps = table(["Hypothesis", "Registered", "What it says", "Status today"], (c.hypotheses || []).map(function (h) {
      var detail = "";
      if (h.type === "conditional_range") {
        detail = Object.keys(h.ranges).map(function (k) { return esc(k.replace(/_/g, " ")) + " " + usd(h.ranges[k][0]) + "–" + usd(h.ranges[k][1]) + (h.observed_vs_ranges ? " (" + esc(h.observed_vs_ranges[k]) + ")" : ""); }).join("; ");
        detail = "If " + esc(h.condition.text) + ": " + detail;
      } else if (h.type === "binary_touch") {
        detail = esc(h.text) + " Desk estimate " + pct(h.probability) + ".";
      } else {
        detail = esc(h.text) + " " + esc(h.interpretation_note || "");
      }
      var mc = h.model_comparison ? "<small>Model comparison (FI-LN-1, uncalibrated): " + pct(h.model_comparison.probability) + " over " + h.model_comparison.horizon_days + " days.</small>" : "";
      return tr(["<strong>" + esc(h.id) + "</strong><small>" + esc(h.source) + "</small>", when(h.registered), detail, esc(h.status) + mc]);
    }), "emily-table--compact");
    var body = '<div class="emily-grid">' + panel("PENGU", "Valuation and supply", val) + panel("Comparables", "Meme-coin valuations", comps) +
      panel("Stress-testing matrix", "PENGU if BTC were at…", matrix, true) +
      (calc ? panel("Calculator", "Try a BTC level and liquidity condition", calc, true) : "") +
      panel("Prior hypotheses", "Earlier PENGU scenarios, kept as hypotheses", hyps + "<p>These are records of earlier views. None is a forecast in the scored ledger and none is treated as a conclusion.</p>", true) + "</div>";
    return section("fi-crypto", "08", "CRYPTO STRESS TEST", "Cryptocurrency valuation and stress testing", "Starts with BTC and PENGU; new assets are added in the registry.", body);
  }

  function challengerSection(d) {
    var c = d.challenger || {};
    var disp = {};
    (c.dispositions || []).forEach(function (x) { disp[x.finding_id] = x; });
    var items = (c.findings || []).map(function (f) {
      var x = disp[f.id] || {};
      return '<article class="emily-panel fi-finding"><div class="feed-kicker">' + chip(f.severity, sevTone[f.severity]) + " " + esc(f.id + " · " + f.category.replace(/_/g, " ")) + "</div><h2>" + esc(f.challenge) + "</h2><ul>" +
        (f.evidence || []).map(function (e) { return "<li>" + esc(e) + "</li>"; }).join("") + "</ul><p><strong>Alternative:</strong> " + esc(f.alternative) + "</p><p><strong>Would fail if:</strong> " + esc(f.would_fail_if) +
        '</p><p class="fi-disposition"><strong>Controller:</strong> ' + esc(x.decision) + " — " + esc(x.action) + "</p></article>";
    }).join("");
    var ind = c.independence || {};
    var body = '<div class="note"><strong>' + esc(c.verdict) + ".</strong> Independence: imports " + esc(ind.imports) + "; inputs " + esc(ind.inputs) + "; own model " + esc(ind.own_model) + "." +
      (c.blocked_issuance ? " <strong>New forecasts were withheld.</strong>" : "") + '</div><div class="emily-grid">' + items + "</div>";
    return section("fi-challenger", "09", "INDEPENDENT CHALLENGER", "Challenger assessment", "The Controller must answer every finding before a forecast is issued.", body);
  }

  function invalidation(d) {
    var rows = (d.invalidation || []).map(function (i) { return tr([esc(i.scope), esc(i.condition)]); });
    return section("fi-invalidation", "10", "INVALIDATION", "Forecast invalidation conditions", "What would make today's forecasts wrong.", table(["Applies to", "Condition"], rows));
  }

  function ledgerSection(d) {
    var L = d.ledger || {}, live = L.live || {}, o = live.overall || {}, cs = live.calibration_status || {};
    var recent = (L.recent || []).map(function (r) {
      var res = r.resolution;
      var outcome = !res ? chip("open", "neutral") : res.status === "data_gap" ? chip("data gap", "watch") :
        r.type === "binary_event" ? chip(res.outcome ? "happened" : "did not happen", res.outcome ? "good" : "neutral") + (isNum(res.brier) ? " <small>Brier " + res.brier.toFixed(3) + "</small>" : "") :
        r.type === "price_range" ? chip(res.inside_90 ? "inside 90% range" : "outside 90% range", res.inside_90 ? "good" : "risk") : esc(res.status || "resolved");
      var what = r.type === "binary_event" ? esc(r.event.definition || "") : r.type === "price_range" ? "Price range to " + esc(r.price_range.horizon_end) + ", median " + usd(r.price_range.quantiles["0.5"]) :
        "Timing: median " + esc(r.timing.median_days) + " days";
      return tr(["<strong>" + esc(r.forecast_id) + "</strong><small>" + when(r.issued_at) + " · " + esc(r.model_version) + "</small>", what, isNum(r.probability) ? pct(r.probability) : "—", esc(r.regime), outcome + (r.superseded_by ? " " + chip("superseded by " + r.superseded_by, "watch") : "")]);
    });
    var pending = (L.pending_batch_preview || []).map(function (p) {
      return tr([esc(p.forecast_id), esc(p.forecast_type), isNum(p.probability) ? pct(p.probability) : "—", esc((p.event && p.event.definition) || (p.price_range ? "median " + usd(p.price_range.quantiles["0.5"]) : ""))]);
    });
    var legacy = L.legacy || {};
    var legacyRows = (legacy.rows || []).slice().reverse().map(function (r) {
      return tr([esc(r.forecast_id), when(r.created_at), when(r.expires_at), esc(r.base_probability) + " / " + esc(r.bull_probability) + " / " + esc(r.bear_probability), esc(r.base_scenario), esc(r.status)]);
    });
    var summary = '<div class="emily-change-grid fi-kpis">' +
      ['Issued|' + num(live.issued), 'Open|' + num(live.open), 'Resolved (binary)|' + num(live.resolved_binary), 'Brier score|' + (isNum(o.brier) ? o.brier.toFixed(3) : "—"),
        'Skill vs base rate|' + (isNum(o.brier_skill) ? o.brier_skill.toFixed(2) : "—"), 'Ledger entries|' + num(L.entries)].map(function (k) {
        var p = k.split("|"); return '<article class="emily-change-card emily-change-card--neutral"><span>' + esc(p[0]) + "</span><strong>" + esc(p[1]) + "</strong></article>";
      }).join("") + "</div>";
    var audit = '<a class="emily-fi-link" href="/btc-pengu-forecast-audit">' +
      '<span>Weekly low audit · December 15, 2026</span>' +
      '<strong>How close were the BTC and PENGU estimates? Compare three methods across 48 weeks. This backtest is separate from the live record. →</strong></a>' +
      '<a class="emily-fi-link" href="/controller-tail-risk-oos">' +
      '<span>Controller tail-risk evaluation · December 31, 2026</span>' +
      '<strong>Out-of-sample weekly-low scores. The Coinbase reconstruction missed 9/9 PENGU crash weeks. →</strong></a>' +
      '<a class="emily-fi-link" href="/emily-vulnerability-index-eval">' +
      '<span>Emily vulnerability evaluation · December 31, 2026</span>' +
      '<strong>The index has no published outcome or horizon. Held-out 7-day AUC 0.31. →</strong></a>';
    var body = audit + summary + '<div class="note"><strong>' + esc(cs.statement) + "</strong> " + esc(cs.rule) + " " + esc(L.policy) + "</div>" +
      (L.head_hash ? '<p class="emily-updated">Ledger head hash <code>' + esc(L.head_hash.slice(0, 16)) + '…</code> · <a href="/forecast-ledger.json">full ledger (JSON)</a></p>' : "") +
      '<div class="emily-grid">' + panel("Recorded forecasts", "Most recent first", table(["Forecast", "Event", "Probability", "Regime at issue", "Outcome"], recent, "emily-table--compact"), true) +
      (pending.length ? panel("Preview batch", "What would be recorded on main (" + num(L.pending_batch_size) + " forecasts)", table(["ID", "Type", "Probability", "Definition"], pending, "emily-table--compact"), true) : "") +
      panel("Legacy council ledger", legacy.count + " records · " + legacy.expired_unreviewed + " expired awaiting review", '<p>' + esc(legacy.why_not_scored) + "</p>" +
        '<details class="fi-details"><summary>Show all legacy records</summary>' + table(["ID", "Created", "Expires", "Base / bull / bear", "Base scenario", "Status"], legacyRows, "emily-table--compact") + "</details>", true) + "</div>";
    return section("fi-ledger", "11", "PERMANENT LEDGER", "Historical forecast accuracy", "Misses stay on the record. Nothing is overwritten.", body);
  }

  function calibration(d) {
    var L = (d.ledger || {}).live || {}, bt = d.backtest || {};
    var seg = (bt.segments || {});
    var rows = ["development", "holdout", "all"].filter(function (k) { return seg[k]; }).map(function (k) {
      var s = seg[k], cov = s.interval_coverage || {};
      return tr([esc(k), num(s.origins), num(s.forecasts), ["FI-LN-1", "FI-FHS-1", "ensemble"].map(function (m) { return isNum((s[m] || {}).brier) ? s[m].brier.toFixed(4) : "—"; }).join(" / "),
        pct((cov.ens || {}).inside_50) + " / " + pct((cov.ens || {}).inside_90)]);
    });
    var body = '<div class="emily-grid">' + panel("Live ledger", "Published forecasts", reliabilityChart(L.calibration, "Live ledger") + "<p>" + esc((L.calibration_status || {}).statement) + "</p>") +
      panel("Walk-forward backtest", "Simulated with the same rules", bt.available ? reliabilityChart(((seg.holdout || {}).calibration_ensemble), "Holdout backtest (ensemble)") : waiting(bt, "Backtest")) +
      (bt.available ? panel("Backtest scores", "Brier score by model (lower is better)", table(["Segment", "Origins", "Forecasts", "Brier LN / FHS / ensemble", "Range coverage 50% / 90%"], rows, "emily-table--compact") +
        (bt.model_review ? "<p><strong>Model review:</strong> " + esc(bt.model_review.holdout_better_model) + " scored better on the holdout by " + bt.model_review.holdout_brier_gap.toFixed(4) + ". " +
          esc((bt.model_review.interval_diagnosis || []).join(" ")) + " " + esc(bt.model_review.action) + "</p>" : "") +
        "<ul>" + (bt.caveats || []).map(function (c) { return "<li>" + esc(c) + "</li>"; }).join("") + "</ul><p class=\"emily-updated\">Origins " + esc(bt.first_origin) + " to " + esc(bt.last_origin) + "; holdout from " + esc(bt.holdout_start) + ".</p>", true) : "") + "</div>";
    return section("fi-calibration", "12", "CALIBRATION", "Probability calibration", "A well-calibrated 30% happens about 30% of the time. Small samples prove nothing.", body);
  }

  function sourcesSection(d) {
    var e = d.evidence || {};
    var rows = (e.records || []).filter(function (r) { return r.kind !== "hypothesis"; }).map(function (r) {
      var value = isNum(r.value) ? (Math.abs(r.value) >= 1e6 ? usd(r.value) : num(r.value, Math.abs(r.value) < 10 ? 4 : 2)) + " " + esc(r.unit === "USD" ? "" : r.unit) : "—";
      var emilyKey = r.id === "emily:oil" ? "oil" : r.id === "emily:dollar" ? "dollar" : null;
      value += staleBadge(emilyKey ? emilyMacroRow(emilySnapshot(), emilyKey) : null);
      return '<tr id="src-' + esc(r.id.replace(/[^a-z0-9]/gi, "-")) + '"><td><strong>' + esc(r.label) + "</strong><small>" + esc(r.id) + "</small></td><td>" + value + "</td><td>" +
        (r.source_url ? '<a href="' + esc(r.source_url) + '">' + esc(r.source_label) + "</a>" : esc(r.source_label)) + " <small>tier " + esc(r.tier) + "</small></td><td>" + when(r.observed_at) +
        (isNum(r.age_hours) ? "<small>" + Math.round(r.age_hours) + " h old</small>" : "") + "</td><td>" + chip(/^unavailable:/.test(r.id) ? "unavailable" : r.freshness, /^unavailable:/.test(r.id) ? "neutral" : freshTone[r.freshness]) +
        "</td><td>" + esc(r.corroboration || "—") + "</td><td>" + esc(r.classification) + (r.note ? "<small>" + esc(r.note) + "</small>" : "") + "</td></tr>";
    });
    var correlated = (e.correlated || []).map(function (c) { return "<li>" + esc(c.a) + " and " + esc(c.b) + " (ρ " + c.correlation + ", n=" + c.observations + "): " + esc(c.treatment) + "</li>"; }).join("");
    var inst = table(["Publisher", "Publication", "Status", "Use"], (d.institutions || []).map(function (i) {
      return tr([esc(i.publisher), '<a href="' + esc(i.url) + '">' + esc(i.title) + "</a>" + (i.published ? "<small>" + esc(i.published) + "</small>" : ""), chip(i.status, i.status === "reviewed" ? "good" : "neutral"), esc(i.use) + (i.review ? ' <a href="' + esc(i.review) + '">Review</a>' : "")]);
    }), "emily-table--compact");
    var rules = "<ol>" + (d.rules || []).map(function (r) { return "<li>" + esc(r) + "</li>"; }).join("") + "</ol>";
    var body = '<div class="note">Data quality <strong>' + esc(e.data_quality) + "</strong> · " + pct(e.required_usable_share) + " of required inputs usable · conflicts: " + esc((e.conflicts || []).join(", ") || "none") +
      " · stale: " + esc((e.stale || []).length) + " · missing: " + esc((e.missing || []).length) + ".</div>" +
      table(["Evidence", "Value", "Source", "Observed", "Freshness", "Corroboration", "Classification"], rows, "fi-evidence-table") +
      '<div class="emily-grid">' + panel("Correlated signals", "Counted once", correlated ? "<ul>" + correlated + "</ul>" : "<p>No pair above |ρ| 0.8 in the last 200 days.</p>") +
      panel("Institutional research", "Register", inst) +
      panel("Non-negotiable rules", "Enforced in code and tests", '<div class="emily-governance">' + rules + "</div>", true) + "</div>";
    return section("fi-sources", "13", "SOURCES", "Source verification and data freshness", "Tier A official · B venue or vendor · C aggregator · D manual research · H hypothesis.", body);
  }

  function render(d) {
    // Regime cards use the verdict label; keep the market name separate.
    if (d.regimes && d.regimes.markets) {
      Object.keys(d.regimes.markets).forEach(function (k) {
        var m = d.regimes.markets[k];
        if (m.verdict == null) { m.verdict = m.label; m.label = ({ btc: "Bitcoin", equities: "US equities", credit: "US credit" })[k] || k; }
      });
    }
    return hero(d) + executive(d) + regimes(d) + crisis(d) + systemicSection(d) + liquidityTable(d) + cycleSection(d) + forecasts(d) + scenarios(d) + crypto(d) +
      challengerSection(d) + invalidation(d) + ledgerSection(d) + calibration(d) + sourcesSection(d);
  }

  function bindCalculator(rootEl, d) {
    var form = rootEl.querySelector("[data-fi-calc]");
    var a = (((d.crypto || {}).assets || {}).PENGU) || {};
    if (!form || !a.stress_matrix || !root.FIStress) return;
    var out = form.querySelector(".fi-calc-out");
    var update = function () {
      var btcLevel = Number(form.elements.btc.value);
      try {
        var r = root.FIStress.stressRange(a.stress_params, a.stress_matrix.reference.asset_price, a.stress_matrix.reference.btc_price, btcLevel, form.elements.cond.value);
        out.innerHTML = "If BTC were at <strong>" + usd(btcLevel) + "</strong>: PENGU <strong>" + usd(r[0]) + " – " + usd(r[1]) + "</strong> over about 30 days. Conditional range, not a probability.";
      } catch (err) {
        out.textContent = "Enter a positive BTC price.";
      }
    };
    form.addEventListener("input", update);
    update();
  }

  var api = { systemicState: systemicState, render: render, usd: usd, esc: esc, emilyStaleNotice: emilyStaleNotice, staleBadge: staleBadge };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }

  var el = document.getElementById("fi-root");
  if (!el) return;
  fetch("/forecast-intelligence.json", { cache: "no-store" })
    .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(function (d) {
      el.innerHTML = render(d);
      bindCalculator(el, d);
      // Links from Agents can arrive before the forecast sections exist.
      var id = root.location && root.location.hash.slice(1);
      var target = id && document.getElementById(id);
      if (target && el.contains(target)) target.scrollIntoView();
    })
    .catch(function (err) {
      el.innerHTML = '<section class="emily-hero"><div class="thesis-eyebrow">Emily · Forecast Intelligence</div><h1>The Forecast Intelligence data is unavailable.</h1><p class="lede">Nothing is shown rather than a stale or partial page. (' + esc(err.message) + ")</p></section>";
    });
})(typeof window !== "undefined" ? window : this);
