"""Optional THS Financial-API verification and public post-close research."""
from __future__ import annotations

from datetime import datetime
import os
import re
import time

import requests

from tools.decision_state import BEIJING, number


class Unavailable(Exception):
    """Safe status for public output. Never propagate response bodies or headers."""


def _get(path, params, deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Unavailable("核验超时")
    try:
        response = requests.get(
            "https://fuyao.aicubes.cn/api/" + path, params=params,
            headers={"X-api-key": os.environ["HITHINK_FINANCE_API_KEY"].strip()},
            timeout=min(5, remaining), allow_redirects=False,
        )
        if response.status_code != 200:
            raise Unavailable(f"HTTP {response.status_code}")
        body = response.json()
    except (requests.RequestException, ValueError):
        raise Unavailable("请求或解析失败") from None
    if isinstance(body, dict) and body.get("code") == 429:
        raise Unavailable("HTTP 429")
    if not isinstance(body, dict) or body.get("code") != 0 or not isinstance(body.get("data"), dict):
        raise Unavailable("接口返回异常")
    return body["data"]


def _check_time(data, now):
    stamp = number(data.get("timestamp"))
    if stamp is None:
        raise Unavailable("缺少时间戳")
    # Lunch and the closing session keep the most recent scheduled quote.
    cutoff = now
    if now.hour >= 15:
        cutoff = now.replace(hour=15, minute=0, second=0, microsecond=0)
    elif (11, 30) <= (now.hour, now.minute) < (13, 0):
        cutoff = now.replace(hour=11, minute=30, second=0, microsecond=0)
    if not cutoff.timestamp() - 300 <= stamp / 1000 <= now.timestamp() + 5:
        raise Unavailable("行情时点异常")


def verify_breadth(primary, target, *, page_size=100, now=None):
    """Compare matched equities. Never add provider row counts to primary coverage."""
    if not os.getenv("HITHINK_FINANCE_API_KEY", "").strip():
        return {"status": "off", "note": "同花顺待配置，采用原行情源"}
    deadline = time.monotonic() + 35
    changes = {}
    total = None
    try:
        while total is None or len(changes) < total:
            page = _get("a-share/prices/snapshot", {"limit": page_size, "offset": len(changes)}, deadline)
            _check_time(page, now or datetime.now(BEIJING))
            if total is None:
                total = page.get("total")
                if type(total) is not int or not 0 < total <= 10000:
                    raise Unavailable("代码总数异常")
            items = page.get("item")
            if page.get("total") != total or not isinstance(items, list) or not 0 < len(items) <= page_size:
                raise Unavailable("分页不完整")
            for row in items:
                code = str(row.get("ticker", ""))
                if not re.fullmatch(r"[0-9]{6}", code) or code in changes:
                    raise Unavailable("代码异常或重复")
                changes[code] = number(row.get("price_change_ratio_pct"))
        matched = [k for k in primary if changes.get(k) is not None and number(primary[k]) is not None]
        if len(changes) != total or total < target or not matched or len(matched) != len(primary):
            raise Unavailable(f"同口径样本不足，匹配 {len(matched)}/{len(primary)}")
        primary_up = sum(primary[k] > 0 for k in matched)
        primary_down = sum(primary[k] < 0 for k in matched)
        up = sum(changes[k] > 0 for k in matched)
        down = sum(changes[k] < 0 for k in matched)
        conflict = (up > down) != (primary_up > primary_down)
        label = "上涨占优判断分歧，暂停新增风险" if conflict else "上涨占优判断一致"
        return {"status": "conflict" if conflict else "matched", "matched": len(matched),
                "note": f"同花顺交叉核验 {len(matched)} 只，主源涨/跌 {primary_up}/{primary_down}，同花顺 {up}/{down}。{label}"}
    except (Unavailable, TypeError, AttributeError, ValueError, OverflowError) as exc:
        reason = str(exc) if isinstance(exc, Unavailable) else "字段异常"
        return {"status": "unavailable", "note": f"同花顺核验中断（{reason}），采用原行情源",
                "stop_requests": reason in {"HTTP 401", "HTTP 403", "HTTP 429"}}


def _rotation(config, now, deadline):
    names = {}
    for tag in ("industry", "cn_concept"):
        wanted = config.get("hithink_boards", {}).get(tag, [])
        if not wanted:
            continue
        catalog = _get("a-share-index/catalog/ths-index-list", {"tag": tag}, deadline)
        for row in catalog["item"]:
            code = row.get("thscode", "")
            if row.get("name") in wanted and re.fullmatch(r"[0-9]{6}\.TI", code):
                names[code] = row["name"]
    if not names:
        return "关注板块待匹配"
    codes = ["000300.SH", *list(names)[:19]]
    quotes = _get("a-share-index/prices/snapshot", {"thscodes": ",".join(codes)}, deadline)
    _check_time(quotes, now)
    moves = {r["thscode"]: number(r.get("price_change_ratio_pct")) for r in quotes["item"]}
    base = moves.get("000300.SH")
    if base is None:
        return "沪深300涨跌幅待核验"
    ranked = sorted(((moves[k] - base, names[k]) for k in codes[1:] if moves.get(k) is not None), reverse=True)
    if not ranked:
        return "关注板块行情待核验"
    return f"板块当日相对沪深300（{len(ranked)}/{len(names)}） " + "、".join(
        f"{name} {delta:+.2f} 个百分点" for delta, name in ranked)


def _financials(config, deadline):
    symbols = []
    for module in config.get("deep_research_modules", []):
        for stock in module.get("a_share_symbols", [])[:1]:
            code = str(stock["code"])
            if re.fullmatch(r"[036][0-9]{5}", code):
                symbols.append(code + (".SH" if code.startswith("6") else ".SZ"))
    if not symbols:
        return "研究样本待配置"
    data = _get("a-share/financials/income-statements-batch",
                {"thscodes": ",".join(symbols[:10]), "period": "annual", "limit": 1}, deadline)
    results = []
    for group in data["item"]:
        if group["thscode"] not in symbols or not group["item"]:
            continue
        item = group["item"][0]
        profit = number(item.get("parent_holder_net_profit"))
        if profit is not None and item.get("currency") == "CNY" and type(item.get("fiscal_year")) is int:
            results.append(f"{group['thscode']} {item['fiscal_year']}年 {profit/1e8:.2f} 亿元")
    return "各主题首只样本年报归母净利润 " + ("、".join(results) or "待披露")


def _events(day, deadline, org):
    endpoint = "dragon-tiger-list" if org else "limit-up-statistics"
    params = {"date": day, **({"board_type": "org"} if org else {})}
    data = _get("a-share/special-data/" + endpoint, params, deadline)
    if data.get("trade_date") != day:
        raise Unavailable("交易日不匹配")
    if org:
        if data.get("board_type") != "org":
            raise Unavailable("机构榜口径异常")
        return f"龙虎榜机构榜涉及 {int(data['stock_count'])} 只股票"
    rate = number(data.get("seal_rate"))
    seal = f"{rate:.1%}" if rate is not None and 0 <= rate <= 1 else "待核验"
    ladder = data.get("exact_boards") or []
    streak = sum(int(row["stock_count"]) for row in ladder if int(row["board_num"]) >= 2)
    tail = f"，连板 {streak} 家" if ladder else ""
    return (f"涨停 {int(data['limit_up_stock_count'])} 家，开板 {int(data['open_stock_count'])} 家，"
            f"封板率 {seal}{tail}")


def postclose_research(config, now):
    """Use only the public watchlist. No holdings, account or decision inputs."""
    if not os.getenv("HITHINK_FINANCE_API_KEY", "").strip():
        return []
    day = now.date().isoformat()
    deadline = time.monotonic() + 20
    notes = []
    for label, query in (
        ("市场情绪", lambda: _events(day, deadline, False)),
        ("龙虎榜", lambda: _events(day, deadline, True)),
        ("板块", lambda: _rotation(config, now, deadline)),
        ("财报", lambda: _financials(config, deadline)),
    ):
        try:
            notes.append(query())
        except (Unavailable, KeyError, IndexError, AttributeError, ValueError, TypeError, OverflowError) as exc:
            reason = str(exc) if isinstance(exc, Unavailable) else "字段待核验"
            notes.append(f"{label}暂缺（{reason}）")
            if reason in {"HTTP 401", "HTTP 403", "HTTP 429", "核验超时"}:
                break
    return notes
