window.EMILY_RESEARCH_LEDGER = {
  "updated_at": "2026-12-13",
  "purpose": "Convert useful conversation ideas into testable research records without feeding unverified claims into Emily's automated market scores.",
  "models_intro": "Both models were scored in December. The June/July low broke, and the Q4 capitulation the second model expected took BTC to $40,811 on 5 December. The question now is whether that low holds.",
  "competing_models": [
    {
      "label": "Model A",
      "title": "The June/July low remains the cycle low",
      "state": "Failed",
      "tone": "failed",
      "confirmation": "BTC support holds, spot demand persists, participation broadens and recovery levels become accepted rather than briefly touched.",
      "failure": "Major support fails with persistent selling, forced deleveraging and weakening cross-asset conditions.",
      "outcome": "Failed on 3 December. BTC closed at $52,753, under the 1 July low of $57,717.55, and the next seven closes stayed under it without trading it (Issue 38)."
    },
    {
      "label": "Model B",
      "title": "A Q4 capitulation was still ahead",
      "state": "Happened",
      "tone": "done",
      "confirmation": "The historical bottoming window coincides with structural price failure, disappearing liquidity and synchronized stress.",
      "failure": "The Q4 review window expires while support holds and the recovery becomes broader and more durable.",
      "outcome": "Played out on 4 and 5 December. 4 December closed at $45,443 on 4.9 times normal volume, and 5 December traded down to $40,811, 67.6% below the all-time high. Whether that low is final is the next question, not settled."
    }
  ],
  "confidence_ladder": [
    {
      "level": "1 · Claim",
      "requirement": "A single post, screenshot or anonymous report.",
      "treatment": "Log only. Never score as confirmation."
    },
    {
      "level": "2 · Corroboration",
      "requirement": "Several independent local or specialist reports agree on the core event.",
      "treatment": "Open a verification review; preserve uncertainty."
    },
    {
      "level": "3 · Operational evidence",
      "requirement": "Observable actions such as closures, transport changes, production outages, rerouting or funding stress.",
      "treatment": "Raise attention even if central authorities have not confirmed the cause."
    },
    {
      "level": "4 · Primary confirmation",
      "requirement": "A responsible company, regional authority or primary institution confirms the event.",
      "treatment": "Update the event state and test economic transmission."
    },
    {
      "level": "5 · International confirmation",
      "requirement": "Multiple authoritative national or international bodies confirm scope and consequences.",
      "treatment": "Use as high-confidence context; market evidence still determines panic."
    }
  ],
  "hypotheses": [
    {
      "id": "health-wildcard-2026",
      "title": "Year-end public-health wildcard",
      "registered": "2026-10-06",
      "horizon": "Through Dec 31, 2026",
      "status": "Unverified · research queue",
      "thesis": "A low-visibility health event could progress from isolated reports to sustained spread before year-end.",
      "confirmation": "Independent evidence of secondary transmission, geographic expansion and operational or behavioral response.",
      "invalidation": "No credible sustained transmission or geographic expansion by the stated deadline.",
      "score_effect": "None until measurable economic or market transmission appears."
    },
    {
      "id": "cycle-low-window-2026",
      "title": "June/July low versus Q4 capitulation",
      "registered": "2026-10-05",
      "horizon": "Nov 30 primary · Dec 31 final",
      "status": "Resolved · Model A failed, Model B happened",
      "thesis": "The recovery and the historical 12–13 month bottoming window supported opposing interpretations that had to remain visible together.",
      "confirmation": "Resolved in December: the 3 December close broke the 1 July low and the 5 December low reached $40,810.66 inside the Q4 window.",
      "invalidation": "Not extended. The open question is now whether $40,810.66 holds as the low, and that is a new test rather than this one moved.",
      "score_effect": "Historical timing is a weak prior, never an automatic Panic Meter input."
    },
    {
      "id": "december-low-holds-2026",
      "title": "The 5 December low holds",
      "registered": "2026-12-13",
      "horizon": "Through Dec 31, 2026",
      "status": "Open",
      "thesis": "The 5 December low of $40,810.66 may prove to be the cycle low after the June/July low failed.",
      "confirmation": "No completed close under $40,810.66, and closes get back above $50,000 and stay there.",
      "invalidation": "A completed UTC close under $40,810.66.",
      "score_effect": "None directly. Price damage and transmission still drive the meters."
    },
    {
      "id": "fast-crash-transmission",
      "title": "A fast crash requires transmission",
      "registered": "2026-10-14",
      "horizon": "Event-driven",
      "status": "Not triggered",
      "thesis": "A rapid move toward severe-tail levels is more credible when a catalyst or self-reinforcing liquidity cascade compresses the timeline; a slower bear-market decline does not require a wildcard.",
      "confirmation": "Order-book thinning, liquidations and funding stress spread into volatility, credit, equities or other liquidity channels.",
      "invalidation": "Price declines in an orderly way while credit, volatility and market depth remain stable.",
      "score_effect": "Transmission evidence—not a target price—drives Active Panic."
    },
    {
      "id": "alt-rotation-proof",
      "title": "Bitcoin leadership is not alt season",
      "registered": "2026-10-05",
      "horizon": "Ongoing",
      "status": "Guardrail active",
      "thesis": "Isolated altcoin winners do not establish broad rotation while BTC dominance remains firm and median alts lag.",
      "confirmation": "Persistent ETH/BTC improvement, more than half of eligible large alts outperforming and sustained BTC-dominance weakness.",
      "invalidation": "Breadth fades, ETH/BTC weakens or BTC dominance remains stable to higher.",
      "score_effect": "Feeds only the BTC / Alt Rotation meter."
    }
  ],
  "governance_rules": [
    "Conversation creates hypotheses; independent data decides whether they survive.",
    "Every historical comparison freezes its exchange, quote currency, timezone and choice of intraday low versus daily close.",
    "Every dated thesis receives a review horizon, confirmation test and invalidation test before the outcome is known.",
    "Deadlines do not move. A missed thesis is marked as a miss rather than quietly extended.",
    "Every favored idea keeps a visible opponent model and the evidence that would make the opponent stronger.",
    "External events change the Panic Meter only through observable market consequences or a documented event-driven review."
  ]
};
