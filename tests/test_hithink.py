"""Offline checks for public market evidence, local risk and advisory roles."""
from datetime import datetime
import json
import os
import unittest
from unittest.mock import Mock, patch

from connectors import hithink
from tools.decision_state import BEIJING, public_market_gate

NOW = datetime(2026, 12, 22, 15, 42, tzinfo=BEIJING)
STAMP = int(NOW.replace(minute=0).timestamp() * 1000)
PRIMARY = {"600519": 1.2, "000001": 0.5}


def page(code, pct, stamp=STAMP):
    return {"total": 2, "timestamp": stamp, "item": [{"ticker": code, "price_change_ratio_pct": pct}]}


def response(data):
    return Mock(status_code=200, json=Mock(return_value={"code": 0, "data": data}))


@patch.dict(os.environ, HITHINK_FINANCE_API_KEY="sample-only")
class HithinkChecks(unittest.TestCase):
    @patch("connectors.hithink.requests.get")
    def test_disabled_makes_no_requests(self, get):
        os.environ.pop("HITHINK_FINANCE_API_KEY")
        self.assertEqual(hithink.verify_breadth(PRIMARY, 2)["status"], "off")
        self.assertEqual(hithink.postclose_research({}, NOW), [])
        get.assert_not_called()

    @patch("connectors.hithink.requests.get")
    def test_pages_and_consistent_breadth(self, get):
        get.side_effect = [response(page("000001", 1)), response(page("600519", 2))]
        check = hithink.verify_breadth(PRIMARY, 2, page_size=1, now=NOW)
        self.assertEqual(check["status"], "matched")
        self.assertEqual([c.kwargs["params"]["offset"] for c in get.call_args_list], [0, 1])
        self.assertFalse(get.call_args.kwargs["allow_redirects"])
        self.assertNotIn("sample-only", json.dumps(check))
        scan = {"scanned_count": 2, "min_rows_target": 3, "verification": check,
                "breadth": {"advancers": 2, "decliners": 0, "flat": 0}}
        self.assertFalse(public_market_gate(scan, True, True, "intraday")["open"])

    @patch("connectors.hithink.requests.get")
    def test_conflict_vetoes_both_public_profiles_and_local_radar(self, get):
        from monitor import broad_market_coverage_gate
        from tools import send_workbench_email_preview as email
        get.side_effect = [response(page("000001", -1)), response(page("600519", -2))]
        check = hithink.verify_breadth(PRIMARY, 2, now=NOW)
        self.assertEqual(check["status"], "conflict")
        scan = {"enabled": True, "scanned_count": 2, "min_rows_target": 2, "verification": check,
                "breadth": {"advancers": 2, "decliners": 0, "flat": 0}}
        for profile in ("intraday_two_of_three_ma20", "postclose_benchmark_ma20"):
            self.assertFalse(public_market_gate(scan, True, True, profile)["open"])
        self.assertTrue(broad_market_coverage_gate({"broad_market_scan": scan})["blocked"])
        with patch.object(email, "index_stop_state", return_value=(True, 3)), \
             patch.object(email, "is_current_a_share_trading_day", return_value=True), \
             patch.object(email, "broad_market_tiers", return_value={"actionable": [{"code": "600519"}]}):
            summary = email.build_scan_summary({}, scan)
        self.assertEqual(summary["actionable_candidates"], [])
        self.assertIn("暂停新增风险", email.build_html({"generated_at": NOW.isoformat()}, scan, summary, True))

    @patch("connectors.hithink.requests.get")
    def test_invalid_or_incomplete_data_cannot_claim_confirmation(self, get):
        for bad in (page("000001", 1), page("600519", None), page("600519", 1, STAMP - 86400000),
                    page("600519", 1, STAMP + 86400000), {"timestamp": STAMP, "total": 2, "item": []}):
            get.side_effect = [response(page("000001", 1)), response(bad)]
            self.assertEqual(hithink.verify_breadth(PRIMARY, 2, now=NOW)["status"], "unavailable")

    @patch("connectors.hithink.requests.get")
    def test_status_errors_never_echo_remote_payload(self, get):
        for status in (200, 401, 429, 500):
            get.return_value = Mock(status_code=status, json=Mock(return_value={"code": 1, "message": "sample-only"}))
            result = hithink.verify_breadth(PRIMARY, 2, now=NOW)
            self.assertEqual(result["status"], "unavailable")
            self.assertNotIn("sample-only", str(result))
        get.reset_mock()
        get.return_value = Mock(status_code=429)
        self.assertIn("429", hithink.postclose_research({}, NOW)[0])
        get.assert_called_once()

    @patch("connectors.hithink.requests.get")
    def test_postclose_evidence_and_date_filter(self, get):
        config = {"hithink_boards": {"industry": ["银行"]},
                  "deep_research_modules": [{"a_share_symbols": [{"code": "600519"}]}]}
        get.side_effect = [response(data) for data in [
            {"trade_date": "2026-12-22", "seal_rate": .625, "open_stock_count": 3, "limit_up_stock_count": 5},
            {"trade_date": "2026-12-21", "board_type": "org", "stock_count": 999},
            {"item": [{"name": "银行", "thscode": "881101.TI"}]},
            {"timestamp": STAMP, "item": [{"thscode": "881101.TI", "price_change_ratio_pct": 1.5},
                                          {"thscode": "000300.SH", "price_change_ratio_pct": .3}]},
            {"item": [{"thscode": "600519.SH", "item": [
                {"fiscal_year": 2025, "currency": "CNY", "parent_holder_net_profit": 400000000}]}]},
        ]]
        notes = hithink.postclose_research(config, NOW)
        self.assertIn("62.5%", notes[0])
        self.assertIn("交易日不匹配", notes[1])
        self.assertIn("银行 +1.20", notes[2])
        self.assertIn("2025年 4.00", notes[3])

    def test_scan_verifies_filtered_primary_universe_once(self):
        import monitor
        rows = [{"f12": "600519", "f14": "示例", "f3": 1.2}, {"f12": "600519", "f3": -2},
                {"f12": "000001", "f14": "ST示例", "f3": -3}]
        with patch.dict(os.environ, BROAD_MARKET_SOURCES="eastmoney,sina", BROAD_MARKET_MAX_PAGES="1",
                        BROAD_MARKET_MIN_ROWS="2", BROAD_MARKET_SCAN_ENABLED="true"), \
             patch.object(monitor, "fetch_market_snapshot_page_from_source", return_value=rows), \
             patch.object(hithink, "verify_breadth", return_value={"status": "matched"}) as verify:
            scan = monitor.run_broad_market_scan({})
        verify.assert_called_once_with({"600519": 1.2}, 2)
        self.assertEqual(scan["scanned_count"], 2)
        self.assertEqual(scan["breadth"]["advancers"], 1)

    def test_research_cannot_release_closed_postclose_gate(self):
        from tools import whole_market_watch_report as report
        scan = {"scanned_count": 5000, "breadth": {"advancers": 4000, "decliners": 1000, "flat": 0},
                "verification": {"status": "conflict", "note": "方向分歧"}}
        with patch.object(report, "run_broad_market_scan", return_value=scan), \
             patch.object(report, "snapshot", return_value={}), \
             patch.object(report, "benchmark_state", return_value={"above_ma20": True}), \
             patch.object(report, "trading_day", return_value=True), \
             patch.object(report, "postclose_research", return_value=["<封板率> 90%"]):
            result = report.build_report({})
        self.assertFalse(result["market_gate"]["decision"]["open"])
        self.assertEqual(result["final_candidates"], [])
        output = report.render_html(result)
        self.assertIn("暂停新增风险", output)
        self.assertIn("&lt;封板率&gt;", output)

    def test_ai_explanation_receives_only_aggregate_market_fields(self):
        from ai_client import generate_ai_summary
        report = {"portfolio": {"cash": "private"}, "results": [{"code": "private"}],
                  "broad_market_scan": {"breadth": {"advancers": 1234}, "results": ["private"]}}
        with patch("ai_client.chat_completion", return_value="研究简报") as chat:
            self.assertEqual(generate_ai_summary(report), "研究简报")
        self.assertNotIn("private", str(chat.call_args))
        self.assertIn("1234", chat.call_args.args[0])
