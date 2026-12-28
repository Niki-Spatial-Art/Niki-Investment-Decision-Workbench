"""Public event research. Quotes and headlines never enter the candidate rules."""
from __future__ import annotations

import json
import re
from datetime import datetime, time, timedelta
from html import escape
from pathlib import Path
from time import sleep
from urllib.parse import urlsplit

import requests

from tools.a_stock_market_data import tencent_quotes
from tools.decision_state import BEIJING, number


def current(stamp, now, hk=False):
    """During breaks compare with the end of the latest open session."""
    close = time(16) if hk else time(15)
    lunch = time(12) if hk else time(11, 30)
    if stamp.date() != now.date() or stamp > now or stamp.time() < time(9, 30):
        return False
    cutoff = min(now.time(), close)
    if lunch <= cutoff < time(13):
        cutoff = lunch
    return datetime.combine(now.date(), cutoff, BEIJING) - stamp <= timedelta(minutes=5)


def hk_quotes(codes):
    symbols = {"rt_hk" + code.split(".")[0]: code for code in codes}
    response = requests.get("https://hq.sinajs.cn/list=" + ",".join(symbols),
                            headers={"Referer": "https://finance.sina.com.cn/"}, timeout=5)
    response.raise_for_status()
    rows = {}
    for line in response.content.decode("gbk", "replace").splitlines():
        key, _, value = line.partition('="')
        code = symbols.get(key.removeprefix("var hq_str_"))
        parts = value.split(",")
        if code and len(parts) >= 19:
            stamp = re.sub(r"\D", "", parts[17] + parts[18])
            rows[code] = {"price": parts[6], "previous_close": parts[3], "quote_time": stamp}
    return rows


def flows(codes):
    ids = ",".join(("1." if c.startswith(("5", "6")) else "0.") + c for c in codes)
    for attempt in range(2):
        try:
            response = requests.get("https://push2.eastmoney.com/api/qt/ulist.np/get",
                                    headers={"User-Agent": "Mozilla/5.0", "Referer": "https://quote.eastmoney.com/"},
                                    params={"fltt": 2, "fields": "f12,f62,f124", "secids": ids}, timeout=5)
            response.raise_for_status()
            break
        except requests.RequestException:
            if attempt:
                raise
            sleep(1)
    result = {}
    for row in (response.json().get("data") or {}).get("diff", []):
        amount, ts = number(row.get("f62")), number(row.get("f124"))
        if ts and amount is not None:
            stamp = datetime.fromtimestamp(ts, BEIJING)
            result[row["f12"]] = (stamp, round(amount / 10000, 2))
    return result


def headlines(now):
    response = requests.get("https://feed.mix.sina.com.cn/api/roll/get",
                            params={"pageid": 153, "lid": 2516, "num": 50, "page": 1}, timeout=5)
    response.raise_for_status()
    items = []
    for row in response.json()["result"]["data"]:
        url = str(row.get("url") or "")
        if not url.startswith("https://") or urlsplit(url).hostname != "finance.sina.com.cn":
            continue
        stamp = datetime.fromtimestamp(int(row["ctime"]), BEIJING)
        if stamp.date() == now.date() and stamp <= now:
            items.append({"title": str(row["title"])[:120], "url": url, "time": stamp.strftime("%H:%M")})
    return items


def optional(fetch, *args):
    try:
        return fetch(*args)
    except (requests.RequestException, OSError, ValueError, TypeError, AttributeError,
            KeyError, IndexError, OverflowError):
        return None


def valid_quote(row, now, hk):
    price, prev = number(row.get("price")), number(row.get("previous_close"))
    if not price or price <= 0 or not prev or prev <= 0:
        return {}
    try:
        stamp = datetime.strptime(str(row.get("quote_time")), "%Y%m%d%H%M%S").replace(tzinfo=BEIJING)
    except ValueError:
        return {}
    if not current(stamp, now, hk):
        return {}
    return {"price": price, "time": stamp.strftime("%H:%M:%S"), "change": round((price / prev - 1) * 100, 2)}


def build_events(config, now=None):
    day = (now or datetime.now(BEIJING)).date().isoformat()
    active = [e for e in config if e["published"] <= e["start"] <= day <= e["through"]]
    if not active:
        return []
    codes = {s["code"] for e in active for s in e["symbols"]}
    a = sorted(c for c in codes if re.fullmatch(r"\d{6}", c))
    hk = sorted(c for c in codes if re.fullmatch(r"\d{5}\.HK", c))
    quotes = {}
    if a:
        quotes.update(optional(tencent_quotes, sorted(set(a + ["510300"]))) or {})
    if hk:
        quotes.update(optional(hk_quotes, hk + ["HSTECH"]) or {})
    money = optional(flows, a) if a else {}
    news = optional(headlines, now or datetime.now(BEIJING))
    if now is None:
        # Some vendors round ticks up to the next second. Wait for the local
        # clock to catch up instead of accepting future timestamps.
        sleep(1)
        now = datetime.now(BEIJING)
    if now.date().isoformat() != day:
        return []
    events = []
    for event in active:
        matches = [item for item in news or [] if any(k in item["title"] for k in event["keywords"])]
        rows = []
        for symbol in event["symbols"]:
            code = symbol["code"]
            is_hk = code.endswith(".HK")
            ref = "HSTECH" if is_hk else "510300"
            q = valid_quote(quotes.get(code) or {}, now, is_hk)
            b = valid_quote(quotes.get(ref) or {}, now, is_hk)
            row = {**symbol, **q, "benchmark": ref, "benchmark_change": b.get("change")}
            if q and b:
                row["excess_pp"] = round(q["change"] - b["change"], 2)
            flow = (money or {}).get(code)
            if q and flow and current(flow[0], now):
                row.update(net_wan=flow[1], flow_time=flow[0].isoformat())
            rows.append(row)
        updates = [u for u in event.get("updates", []) if event["published"] <= u["date"] <= day]
        events.append({**event, "observed_at": now.isoformat(timespec="seconds"), "updates": updates,
                       "flow_available": bool(money),
                       "symbols": rows, "headlines": matches[:3], "news_available": news is not None})
    return events


def link(url, title):
    label = escape(title)
    if not url.startswith("https://"):
        return label
    return f'<a href="{escape(url)}">{label}</a>'


def signed(value, suffix=""):
    return "—" if value is None else f"{value:+.2f}{suffix}"


def render_events(events):
    out = []
    for event in events:
        out.append(f"<h2>事件跟踪 · {escape(event['title'])}</h2>"
                   f"<p>{link(event['url'], event['source'])} · {escape(event['published'])}　"
                   f"{escape(event['reported'])}</p>"
                   "<p>按业务关联选取样本。股价同步波动无法确认涉事责任或订单增量。</p>"
                   "<table style='width:100%;font-size:13px;text-align:left'><tr>"
                   "<th>样本</th><th>角色</th><th>北京时间</th><th>最新价</th>"
                   "<th>日涨跌</th><th>相对基准<br>百分点</th><th>主力净额<br>万元</th></tr>")
        for row in event["symbols"]:
            cells = [row["name"] + " " + row["code"], row["role"], row.get("time", "待核价"),
                     str(row.get("price", "—")), signed(row.get("change"), "%"),
                     signed(row.get("excess_pp")), signed(row.get("net_wan"))]
            out.append("<tr>" + "".join(f"<td>{escape(v)}</td>" for v in cells) + "</tr>")
        out.append("</table><p>腾讯 A 股与沪深300 ETF（510300）对比，单位为元。新浪港股与恒生科技指数对比，单位为港元。"
                   "主力净额采用东方财富 A 股估算值。缺失或过期数据记为 —。</p>")
        if not event.get("flow_available") and any(s["benchmark"] == "510300" for s in event["symbols"]):
            out.append("<p>本次资金数据缺失，资金方向待核实。</p>")
        for update in event.get("updates", []):
            out.append(f"<p>跟进记录　{escape(update['date'])}　{link(update['url'], update['source'])}　"
                       f"{escape(update['summary'])}</p>")
        news = " · ".join(link(h["url"], h["time"] + " " + h["title"]) for h in event["headlines"])
        status = "本批无匹配标题" if event["news_available"] else "资讯源暂不可用"
        out.append(f"<p><strong>新浪滚动新闻 · 待核实</strong>　{news or status}</p>"
                   f"<p><strong>跟进至 {escape(event['through'])}</strong>　{escape(event['follow_up'])}</p>"
                   f"<p><strong>反证</strong>　{escape(event['invalidation'])}</p>")
    return "".join(out)


if __name__ == "__main__":
    path = Path(__file__).resolve().parents[1] / "watchlists" / "whole_market_watchlist.json"
    config = json.loads(path.read_text(encoding="utf-8"))
    print(json.dumps(build_events(config["event_watch"]), ensure_ascii=False, indent=2))
