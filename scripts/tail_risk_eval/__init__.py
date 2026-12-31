"""Evaluation-only harness for Controller tail-risk forecasts.

This package does not issue forecasts, write ledger records, or change live
Controller / Forecast Intelligence / Challenger behaviour.
"""

from .protocol import PROTOCOL_ID

__all__ = ["PROTOCOL_ID"]
