#!/usr/bin/env python3
"""Run the frozen tail-risk evaluation and write JSON results."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from .diagnose import run_diagnosis
from .evaluate import ASSET_SPLITS, run_evaluation
from .protocol import PROTOCOL_FROZEN_ON, PROTOCOL_ID, PROTOCOL_NOTE

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "docs" / "audits" / "controller-tail-risk-oos-results.json"


def _default(obj):
    if isinstance(obj, date):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {str(k): v for k, v in obj.items()}
    raise TypeError(type(obj))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()
    payload = {
        "protocol_id": PROTOCOL_ID,
        "protocol_frozen_on": PROTOCOL_FROZEN_ON.isoformat(),
        "protocol_note": PROTOCOL_NOTE,
        "split": {asset: {k: v.isoformat() for k, v in split.items()} for asset, split in ASSET_SPLITS.items()},
        "diagnosis": run_diagnosis(),
        "evaluation": run_evaluation(),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, default=_default) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
