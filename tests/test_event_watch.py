import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from tools import event_watch as watch
from tools import whole_market_watch_report as daily
from tools.decision_state import BEIJING


NOW = datetime(2026, 12, 28, 15, 40, tzinfo=BEIJING)


def quote(stamp, price):
    return {"quote_time": "20261228" + stamp, "price": price, "previous_close": 100}


class EventTests(unittest.TestCase):
    def setUp(self):
        cfg = daily.read_json(daily.ROOT / "watchlists/whole_market_watchlist.json")
        self.events = cfg["event_watch"]
        self.events[0].update(published="2026-12-27", start="2026-12-28", through="2027-01-08")
        self.a = patch.object(watch, "tencent_quotes", return_value={
            "600588": quote("150000", 98), "510300": quote("150000", 99),
            "512800": quote("112000", 102)}).start()
        self.hk = patch.object(watch, "hk_quotes", return_value={
            "00268.HK": quote("153900", 96), "HSTECH": quote("153900", 97)}).start()
        self.money = patch.object(watch, "flows", return_value={
            "600588": (NOW.replace(minute=0), -10), "512800": (NOW, 10)}).start()
        self.news = patch.object(watch, "headlines", return_value=[
            {"url": "https://finance.sina.com.cn/example", "time": "13:00", "title": "金蝶 <b>更新</b>"},
            {"url": "https://finance.sina.com.cn/other", "time": "14:00", "title": "无关标题"}]).start()
        self.addCleanup(patch.stopall)

    def test_different_sessions_and_roundtrip(self):
        self.events[0]["updates"] = [
            {"date": "2026-12-28", "source": "公告", "url": "https://example.org", "summary": "当日记录"},
            {"date": "2026-12-29", "source": "公告", "url": "https://example.org", "summary": "次日记录"}]
        events = watch.build_events(self.events, NOW)
        rows = {s["code"]: s for s in events[0]["symbols"]}
        self.assertEqual(rows["600588"]["excess_pp"], -1)
        self.assertEqual(rows["600588"]["net_wan"], -10)
        self.assertEqual(rows["00268.HK"]["excess_pp"], -1)
        self.assertNotIn("price", rows["512800"])
        self.assertNotIn("net_wan", rows["512800"])
        page = daily.render_html(json.loads(json.dumps({"event_watch": events})))
        self.assertIn("金蝶 &lt;b&gt;", page)
        self.assertIn("当日记录", page)
        self.assertNotIn("次日记录", page)
        self.assertNotIn("无关标题", page)
        self.assertNotIn("事件跟踪", daily.render_html({}))

    def test_time_window(self):
        for delta in (-1, 12):
            self.assertEqual(watch.build_events(self.events, NOW + timedelta(days=delta)), [])
        self.a.assert_not_called()
        self.news.assert_not_called()
        for stamp in ("154001", "150000"):
            self.assertFalse(watch.valid_quote(quote(stamp, 99), NOW, True))
        self.assertFalse(watch.valid_quote(quote("150000", 99), NOW + timedelta(days=1), False))

    def test_partial_outage(self):
        self.a.side_effect = TimeoutError()
        self.hk.return_value.pop("HSTECH")
        self.money.side_effect = ValueError()
        self.news.side_effect = KeyError()
        events = watch.build_events(self.events, NOW)
        self.assertFalse(events[0]["news_available"])
        for row in events[0]["symbols"]:
            self.assertNotIn("excess_pp", row)
        self.assertIn("待核价", watch.render_events(events))
        self.assertIn("资金数据缺失", watch.render_events(events))

    def test_saved_report_deduplicates_and_resends_without_fetching(self):
        report = {"event_watch": watch.build_events(self.events, NOW),
                  "as_of_date": "2026-12-28", "a_share_trading_day": True}
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily, "ROOT", Path(tmp)), \
             patch.object(daily, "build_report", return_value=report) as build, \
             patch.object(daily, "send_email") as send, patch("builtins.print"):
            (Path(tmp) / "cfg.json").write_text("{}", encoding="utf-8")
            with patch("sys.argv", ["daily", "--config", "cfg.json"]):
                daily.main()
                daily.main()
            lines = (Path(tmp) / "reports/whole_market_watch_history.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["event_watch"], report["event_watch"])
            send.assert_not_called()
            with patch("sys.argv", ["daily", "--resend-existing"]):
                daily.main()
            self.assertEqual(build.call_count, 2)
            self.assertIn("事件跟踪", send.call_args.args[1])

    def test_market_decision_independent(self):
        with patch.object(daily, "run_broad_market_scan", return_value={}), \
             patch.object(daily, "snapshot", return_value={"quotes": self.a.return_value}), \
             patch.object(daily, "now_beijing", return_value=NOW), \
             patch.object(daily, "postclose_research", return_value=[]), \
             patch.object(daily, "build_events", return_value=[{"id": "test"}]):
            report = daily.build_report({"event_watch": self.events})
        self.assertEqual(report["event_watch"], [{"id": "test"}])
        self.assertFalse(report["market_gate"]["decision"]["open"])
        self.assertEqual(report["final_candidates"], [])


class ProviderTests(unittest.TestCase):
    @patch.object(watch.requests, "get")
    def test_provider_formats(self, get):
        get.return_value.content = (
            'var hq_str_rt_hk00268="K,K,10,10,11,8,9,0,0,0,0,0,0,0,0,0,0,2026/12/28,15:39:00,0";'
        ).encode()
        quote_row = watch.hk_quotes(["00268.HK"])["00268.HK"]
        self.assertEqual(watch.valid_quote(quote_row, NOW, True)["change"], -10)
        get.return_value.json.return_value = {"data": {"diff": [
            {"f12": "600588", "f124": NOW.timestamp(), "f62": -234500}]}}
        self.assertEqual(watch.flows(["600588"])["600588"], (NOW, -23.45))
        get.return_value.json.return_value = {"result": {"data": [
            {"url": "https://finance.sina.com.cn/1", "title": "金蝶", "ctime": NOW.timestamp()},
            {"url": "https://finance.sina.com.cn/2", "title": "用友", "ctime": NOW.timestamp()+500},
            {"url": "https://example.com/1", "title": "金蝶", "ctime": NOW.timestamp()}]}}
        self.assertEqual([x["title"] for x in watch.headlines(NOW)], ["金蝶"])
