"""Run the frozen Emily vulnerability evaluation and write JSON results."""

from __future__ import annotations

import json
from pathlib import Path

from .evaluate import run

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "docs" / "audits" / "emily-vulnerability-index-eval-results.json"


def main() -> None:
    result = run()
    DEFAULT_OUT.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    cov = result["coverage"]
    print(f"protocol {result['protocol_id']}")
    print(f"published rows {cov['published_rows']} vulnerability {cov['vulnerability_min']}-{cov['vulnerability_max']}")
    primary = result["published_coinbase"]["btc_dd_30d_20"]
    vuln = primary["scores"]["vulnerability"]["test"]
    print(
        "published test btc_dd_30d_20 "
        f"n={vuln['n']} auc={vuln['roc_auc']} events={primary['test_event_rate']}"
    )
    recon = result["reconstruction_coinbase"]["btc_dd_30d_20"]["scores"]["vulnerability"]["test"]
    print(f"recon test btc_dd_30d_20 n={recon['n']} auc={recon['roc_auc']}")
    print(f"wrote {DEFAULT_OUT}")


if __name__ == "__main__":
    main()
