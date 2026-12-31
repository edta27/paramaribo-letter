#!/usr/bin/env python3
"""Build Paramaribo Letter's Forecast Intelligence data (public/forecast-intelligence.json).

    python3 scripts/build_forecast_intelligence.py            # fetch, compute, preview (no ledger writes)
    python3 scripts/build_forecast_intelligence.py --offline  # cached data only
    python3 scripts/build_forecast_intelligence.py --publish  # main branch only: record forecasts in the ledger
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from forecast_intelligence.controller import main  # noqa: E402

if __name__ == "__main__":
    main()
