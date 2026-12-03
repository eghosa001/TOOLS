"""Offline safety checks for monitoring diagnostics."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from monitor_health import diagnose, HOUR, BAR, SHADOW_RESTART_MS
from ai_signal_shadow import build_report


class MonitorHealth(unittest.TestCase):
    def test_gap_never_changes_ledger(self):
        paper = {"last_checked_ms": SHADOW_RESTART_MS - 200 * HOUR,
                 "position": {"side": -1}, "equity_usd": 150.2,
                 "trades": [], "risk_events": []}
        before = dict(paper)
        report = diagnose(paper, {"signals": []}, SHADOW_RESTART_MS)
        self.assertEqual(report["paper"]["status"], "manual_reconciliation_required")
        self.assertEqual(report["paper"]["age_hours"], 200)
        self.assertEqual(paper, before)

    def test_expired_candle_windows_not_fabricated(self):
        row = {"candle_end_ms": SHADOW_RESTART_MS,
               "status": "unavailable_no_paid_api_opt_in", "ai_signal": None}
        report = diagnose({}, {"signals": [row]}, SHADOW_RESTART_MS + BAR + 2 * HOUR)
        shadow = report["shadow"]
        self.assertEqual(shadow["expected_expired_windows_since_restart"], 2)
        self.assertEqual(shadow["captured_expired_windows_since_restart"], 1)
        self.assertEqual(shadow["missed_expired_windows_since_restart"], 1)
        self.assertEqual(shadow["genuine_response_id_records"], 0)

    def test_unexpired_window_not_missed(self):
        report = diagnose({}, {"signals": []}, SHADOW_RESTART_MS + HOUR)
        self.assertEqual(report["shadow"]["missed_expired_windows_since_restart"], 0)

    def test_claim_without_response_id_is_not_a_real_signal(self):
        row = {"status": "valid_ai_signal", "ai_signal": "HOLD", "model": "test",
               "issued_utc": "2026-12-04T00:23:00+00:00",
               "candle_end_utc": "2026-12-04T00:00:00+00:00", "result": None}
        report = build_report({"signals": [row]})
        self.assertEqual(report["actual_ai_calls"], 0)
        self.assertEqual(report["unverified_claimed_signals"], 1)
        self.assertIsNone(report["matched_ai_accuracy_pct"])

    def test_matched_scores_only_compare_directional_pairs(self):
        base = {"status": "valid_ai_signal", "model": "offline-test",
                "issued_utc": "2026-12-04T00:23:00+00:00",
                "candle_end_utc": "2026-12-04T00:00:00+00:00",
                "response_id": "offline-test-only", "ai_signal": "BUY"}
        matched = dict(base, baseline_side=-1, result={
            "correct_direction_after_cost": True, "ai_hypothetical_net_pct": 1.0,
            "baseline_hypothetical_net_pct": -1.4})
        unmatched = dict(base, baseline_side=0, result={
            "correct_direction_after_cost": False, "ai_hypothetical_net_pct": -1.0,
            "baseline_hypothetical_net_pct": None})
        report = build_report({"signals": [matched, unmatched]})
        self.assertEqual(report["resolved_agreement_opportunities"], 1)
        self.assertEqual(report["matched_ai_accuracy_pct"], 100)
        self.assertEqual(report["matched_baseline_accuracy_pct"], 0)


if __name__ == "__main__":
    unittest.main()
