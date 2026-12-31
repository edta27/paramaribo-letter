import unittest

from editorial_forecast_ledger.schema import validate_correction, validate_forecast, validate_issue_timing
from editorial_forecast_ledger.tests.fixtures import binary_forecast, mece_forecast
from editorial_forecast_ledger.validate import validate_issue_html


class SchemaTests(unittest.TestCase):
    def test_valid_mece_entry(self):
        self.assertEqual(validate_forecast(mece_forecast()), [])

    def test_valid_binary_entry(self):
        self.assertEqual(validate_forecast(binary_forecast()), [])

    def test_missing_horizon(self):
        payload = mece_forecast()
        del payload["horizon"]
        problems = validate_forecast(payload)
        self.assertTrue(any("horizon" in p for p in problems))

    def test_missing_event_definition(self):
        payload = mece_forecast()
        del payload["outcomes"][0]["event"]
        problems = validate_forecast(payload)
        self.assertTrue(any("event definition" in p for p in problems))

    def test_probability_mismatch(self):
        payload = mece_forecast()
        payload["outcomes"][0]["published_probability_pct"] = 40
        payload["outcomes"][0]["probability"] = 0.40
        problems = validate_forecast(payload)
        self.assertTrue(any("sum to" in p for p in problems))

    def test_published_pct_disagrees_with_fraction(self):
        payload = binary_forecast()
        payload["outcomes"][0]["probability"] = 0.90
        problems = validate_forecast(payload)
        self.assertTrue(any("does not match" in p for p in problems))

    def test_missing_resolution_source(self):
        payload = mece_forecast()
        payload["resolution"]["data_source"] = ""
        problems = validate_forecast(payload)
        self.assertTrue(any("resolution data source" in p for p in problems))

    def test_issue_draft_flag_only_detects_missing_horizon(self):
        html = """
        <p>The paths below are a distribution for the road from this freeze. They are not a calendar.</p>
        <table><thead><tr><th>Path</th><th>Weight</th><th>Claim</th><th>Confirms</th></tr></thead>
        <tbody>
        <tr><td>July low reclaimed</td><td>8%</td><td>A later UTC close gets back above $57,717.55.</td><td>A UTC close above $57,717.55</td></tr>
        <tr><td>Above $50,000</td><td>26%</td><td>A UTC close above $50,000.</td><td>A UTC close above $50,000</td></tr>
        <tr><td>Under $50,000</td><td>58%</td><td>Closes stay under $50,000.</td><td>Completed closes remain below $50,000</td></tr>
        <tr><td>Severe tail</td><td>8%</td><td>A close under the low.</td><td>A UTC close under $40,810.66</td></tr>
        </tbody></table>
        """
        problems = validate_issue_html(html)
        self.assertTrue(any("horizon" in p for p in problems))

    def test_probability_only_correction_cannot_change_weights(self):
        original = binary_forecast()
        for outcome in original["outcomes"]:
            outcome.pop("published_probability_pct")
        replacement = binary_forecast()
        for outcome in replacement["outcomes"]:
            outcome.pop("published_probability_pct")
        replacement["outcomes"][0]["probability"] = 0.90
        replacement["outcomes"][1]["probability"] = 0.10
        problems = validate_correction({
            "forecast_id": original["forecast_id"],
            "reason": "make the score look better",
            "replacement": replacement,
        }, original)
        self.assertTrue(any("published probabilities" in p for p in problems))

    def test_late_issue_record_is_not_prospective(self):
        problems = validate_issue_timing(mece_forecast(), "2027-01-08T00:00:00Z")
        self.assertTrue(any("after horizon.end" in p for p in problems))
