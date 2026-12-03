"""Read-only monitoring diagnostics. Never writes trading or AI ledgers."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path

HOUR = 3600000
BAR = 12 * HOUR
# Automatic monitoring was restored on Dec 3; first eligible close is Dec 4.
SHADOW_RESTART_MS = int(datetime(2026, 12, 4, tzinfo=timezone.utc).timestamp() * 1000)


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat() if ms is not None else None


def diagnose(paper, shadow, now):
    last = paper.get("last_checked_ms")
    age = (now - last) / HOUR if last is not None else None
    rows = shadow.get("signals", [])
    seen = {int(row["candle_end_ms"]) for row in rows}
    # A close is not missed until its two-hour issue window expires.
    due = ((now - 2 * HOUR) // BAR) * BAR
    expected = max(0, (due - SHADOW_RESTART_MS) // BAR + 1)
    captured = sum(SHADOW_RESTART_MS <= end <= due and end % BAR == 0 for end in seen)
    valid = [r for r in rows if r.get("status") == "valid_ai_signal" and
             r.get("response_id") and r.get("model") and r.get("ai_signal") in ("BUY", "SELL", "HOLD")]
    latest = max(seen, default=None)
    return {
        "generated_at_utc": iso(now),
        "paper": {
            "last_observation_utc": iso(last),
            "age_hours": round(age, 3) if age is not None else None,
            "status": ("manual_reconciliation_required" if age is not None and age > 36
                       else "stale" if age is None or age > 2.5 else "fresh"),
            "elapsed_full_hours_since_observation": max(0, int(age)) if age is not None else None,
            "last_recorded_equity_usd_not_current": paper.get("equity_usd"),
            "position_open_in_ledger": bool(paper.get("position")),
            "recorded_losses": sum(float(t["net_usd"]) < 0 for t in paper.get("trades", [])),
            "recorded_risk_events": len(paper.get("risk_events", [])),
            "permanent_risk_lock": bool(paper.get("permanent_risk_lock")),
        },
        "shadow": {
            "coverage_start_utc": iso(SHADOW_RESTART_MS),
            "last_recorded_candle_end_utc": iso(latest),
            "expected_expired_windows_since_restart": expected,
            "captured_expired_windows_since_restart": captured,
            "missed_expired_windows_since_restart": expected - captured,
            "historical_pre_restart_coverage": "not established",
            "genuine_response_id_records": len(valid),
            "unverified_valid_signal_records": sum(r.get("status") == "valid_ai_signal" for r in rows) - len(valid),
            "unavailable_records": sum(str(r.get("status", "")).startswith("unavailable") for r in rows),
            "resolved_verified_signals": sum(isinstance(r.get("result"), dict) for r in valid),
        },
        "safety": "Diagnostic only. No fills, balance resets, historical votes, orders or model calls.",
    }


def public_market_check(position):
    import ccxt
    ex = ccxt.krakenfutures({"enableRateLimit": True, "timeout": 15000})
    try:
        ex.load_markets()
        market = ex.market("ETH/USD:USD")
        if market["id"] != "PF_ETHUSD" or not market.get("active", True):
            raise ValueError("Unexpected ETH contract")
        ticker = ex.fetch_ticker("ETH/USD:USD")
        quote = float(ticker["last"])
        if not math.isfinite(quote) or quote <= 0:
            raise ValueError("Invalid quote")
        return {"status": "public_quote_observed", "quote": quote,
                "observed_at_utc": iso(ex.milliseconds()),
                "exchange_timestamp_utc": iso(ticker.get("timestamp")),
                "quote_beyond_recorded_stop": (
                    quote <= position["stop"] if position["side"] == 1 else quote >= position["stop"]
                ) if position else None,
                "note": "Current quote only; does not establish past stop or funding outcomes."}
    finally:
        ex.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--public-quote", action="store_true")
    p.add_argument("--output", default="crypto-consensus/monitor_health.json")
    args = p.parse_args()
    base = Path(__file__).resolve().parent
    paper = json.loads((base / "forward_paper_state.json").read_text())
    shadow = json.loads((base / "ai_shadow_state.json").read_text())
    report = diagnose(paper, shadow, int(datetime.now(timezone.utc).timestamp() * 1000))
    if args.public_quote:
        try:
            report["market"] = public_market_check(paper.get("position"))
        except Exception as exc:
            report["market"] = {"status": "public_quote_failed", "error_type": type(exc).__name__}
    dest = Path(args.output)
    dest.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
