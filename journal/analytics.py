"""Deterministic maths only: deals -> trades -> statistics, pattern flags and rule tracking.

All times are MT5 *server* time, so "a day" matches the broker's day.
"""
from collections import defaultdict
from statistics import median

BUY, SELL, BALANCE, BONUS = 0, 1, 2, 6   # MT5 ENUM_DEAL_TYPE
CREDIT = 3
IN, OUT, INOUT, OUT_BY = 0, 1, 2, 3      # MT5 ENUM_DEAL_ENTRY
EPS = 1e-8
DAY = 86400


def money(d):
    return d["profit"] + d["commission"] + d["swap"] + d["fee"]


def is_flow(d):
    """Money moving in or out, as opposed to trading results."""
    return d["type"] in (BALANCE, BONUS)


def build_trades(deals):
    """Group deals into round-trip trades. Handles scaling in, partial closes and netting reversals."""
    open_, done = {}, []
    for d in sorted(deals, key=lambda d: (d["time"], d["ticket"])):
        if d["type"] not in (BUY, SELL):
            continue
        key = (d["account_id"], d["position_id"])
        t = open_.get(key)
        vol = d["volume"]
        if d["entry"] == IN:
            if t is None:
                open_[key] = t = _new_trade(d, vol)
            else:
                total = t["volume"] + vol
                t["entry_price"] = (t["entry_price"] * t["volume"] + d["price"] * vol) / total
                t["volume"], t["remaining"] = total, t["remaining"] + vol
                t["risk"] += d["risk"]
            t["pnl"] += money(d)
            t["costs"] += d["commission"] + d["swap"] + d["fee"]
            continue
        if t is None:      # opening deal is older than the synced history
            continue
        closing = min(vol, t["remaining"])
        closed_before = t["volume"] - t["remaining"]
        t["exit_price"] = (t["exit_price"] * closed_before + d["price"] * closing) / (closed_before + closing)
        t["remaining"] -= closing
        t["pnl"] += money(d)
        t["costs"] += d["commission"] + d["swap"] + d["fee"]
        if t["remaining"] <= EPS:
            t["close_time"] = d["time"]
            done.append(open_.pop(key))
            if d["entry"] == INOUT and vol - closing > EPS:   # reversal opens the other side
                open_[key] = _new_trade(d, vol - closing)
    for t in done + list(open_.values()):
        t["duration"] = (t["close_time"] - t["open_time"]) if t["close_time"] else None
        t["r"] = t["pnl"] / t["risk"] if t["risk"] > EPS and t["close_time"] else None
    return sorted(done, key=lambda t: t["close_time"]), list(open_.values())


def _new_trade(d, vol):
    return {"account_id": d["account_id"], "id": d["ticket"], "position_id": d["position_id"],
            "symbol": d["symbol"], "side": "buy" if d["type"] == BUY else "sell",
            "volume": vol, "remaining": vol, "entry_price": d["price"], "exit_price": 0.0,
            "open_time": d["time"], "close_time": None, "sl": d["sl"], "tp": d["tp"],
            "risk": d["risk"], "pnl": 0.0, "costs": 0.0}


def stats(trades):
    pnls = [t["pnl"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    rs = [t["r"] for t in trades if t["r"] is not None]
    n = len(pnls)
    return {
        "trades": n, "net": sum(pnls), "costs": sum(t["costs"] for t in trades),
        "win_rate": len(wins) / n if n else None,
        "profit_factor": sum(wins) / -sum(losses) if losses else None,
        "expectancy": sum(pnls) / n if n else None,
        "avg_win": sum(wins) / len(wins) if wins else None,
        "avg_loss": sum(losses) / len(losses) if losses else None,
        "avg_r": sum(rs) / len(rs) if rs else None, "r_count": len(rs),
    }


def performance(deals):
    """Time-weighted growth: deposits and withdrawals change capital, never the return."""
    balance, index, peak, max_dd = 0.0, 1.0, 1.0, 0.0
    deposits = withdrawals = 0.0
    curve = []
    for d in sorted(deals, key=lambda d: (d["time"], d["ticket"])):
        if d["type"] == CREDIT:
            continue
        amount = money(d)
        if is_flow(d):
            balance += amount
            if amount > 0:
                deposits += amount
            else:
                withdrawals -= amount
        else:
            if balance > EPS:
                index *= max(0.0, 1 + amount / balance)
            balance += amount
            peak = max(peak, index)
            max_dd = max(max_dd, 1 - index / peak)
        point = {"time": d["time"], "balance": round(balance, 2), "growth": round((index - 1) * 100, 4)}
        if curve and curve[-1]["time"] == d["time"]:
            curve[-1] = point
        else:
            curve.append(point)
    return {"growth": (index - 1) * 100, "max_drawdown": max_dd * 100,
            "deposits": deposits, "withdrawals": withdrawals, "curve": curve}


def breakdown(trades, key):
    groups = defaultdict(list)
    for t in trades:
        groups[key(t)].append(t)
    return [{"label": k, **stats(v)} for k, v in groups.items()]


def behavior(trades, revenge_minutes=15):
    """Rule-based pattern flags. They point at trades worth reviewing; they do not judge intent."""
    by_account = defaultdict(list)
    for t in trades:
        by_account[t["account_id"]].append(t)
    hits = defaultdict(list)
    for ts in by_account.values():
        opened = sorted(ts, key=lambda t: t["open_time"])
        closed = sorted(ts, key=lambda t: t["close_time"])
        per_day = defaultdict(list)
        for t in opened:
            per_day[t["open_time"] // DAY].append(t)
        day_limit = max(5, 2 * median(len(v) for v in per_day.values())) if per_day else 5
        sizes = defaultdict(list)
        for t in opened:
            prior = [c for c in closed if c["close_time"] <= t["open_time"]]
            last = prior[-1] if prior else None
            if last and last["pnl"] < 0:
                if (t["open_time"] - last["close_time"] <= revenge_minutes * 60
                        and t["volume"] >= last["volume"] - EPS):
                    hits["revenge"].append(t)
                history = sizes[t["symbol"]]
                if len(history) >= 5 and t["volume"] > 1.5 * median(history) + EPS:
                    hits["size_up"].append(t)
            today = [c for c in prior if c["close_time"] // DAY == t["open_time"] // DAY]
            if len(today) >= 3 and all(c["pnl"] < 0 for c in today[-3:]):
                hits["tilt"].append(t)
            if not t["sl"]:
                hits["no_stop"].append(t)
            sizes[t["symbol"]].append(t["volume"])
        for day in per_day.values():
            hits["overtrading"].extend(day[int(day_limit):])
    wins = [t["duration"] for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] < 0]
    if len(wins) >= 5 and len(losses) >= 5:
        typical = median(wins)
        if median(t["duration"] for t in losses) > 1.5 * typical:
            hits["held_losers"] = [t for t in losses if t["duration"] > 1.5 * typical]
    rules = {
        "revenge": ("Quick re-entry after a loss",
                    f"Opened within {revenge_minutes} min of a loss with the same or bigger size."),
        "size_up": ("Size increase after a loss",
                    "Lot size over 1.5x your usual for that symbol, straight after a loss."),
        "overtrading": ("Unusually busy days",
                        "Trades beyond twice your typical daily count (at least 5)."),
        "tilt": ("Trading through a losing streak",
                 "Opened after 3 losses in a row on the same day."),
        "held_losers": ("Losers held longer than winners",
                        "Losing trades open over 1.5x your typical winning trade."),
        "no_stop": ("No stop loss at entry", "No stop was recorded on the opening order."),
    }
    return [{"key": k, "title": title, "rule": rule, "count": len(hits[k]),
             "net": sum(t["pnl"] for t in hits[k]),
             "trades": [{"account_id": t["account_id"], "id": t["id"]} for t in hits[k]]}
            for k, (title, rule) in rules.items()]


def prop_status(account, deals, snapshots, trades):
    """Track funded/challenge limits. An estimate: your firm's own dashboard is the authority."""
    deals = sorted(deals, key=lambda d: (d["time"], d["ticket"]))
    first = next((d for d in deals if d["type"] == BALANCE and d["profit"] > 0), None)
    start = account["start_balance"] or (first["profit"] if first else None)
    if not start:
        return None
    now = account["server_time"] or (deals[-1]["time"] if deals else 0)
    today = now // DAY * DAY
    balance = account["balance"] or 0.0
    equity = account["equity"] if account["equity"] is not None else balance
    day_open = balance - sum(money(d) for d in deals if d["time"] >= today and d["type"] != CREDIT)
    lows = [s["equity"] for s in snapshots if s["time"] >= today] + [equity]
    out = {"start": start, "balance": balance, "equity": equity}
    if account["daily_loss_pct"]:
        limit = start * account["daily_loss_pct"] / 100
        used = max(0.0, day_open - min(lows))
        out["daily"] = {"limit": limit, "used": used, "floor": day_open - limit,
                        "now": max(0.0, day_open - equity), "breached": used >= limit}
    if account["max_loss_pct"]:
        limit = start * account["max_loss_pct"] / 100
        floor = start - limit
        trailing = account["max_loss_mode"] == "trailing"
        running, peak, breached = 0.0, start, False
        events = [(d["time"], 0, d) for d in deals if d["type"] != CREDIT]
        events += [(s["time"], 1, s) for s in snapshots]
        for _, is_snap, e in sorted(events, key=lambda x: (x[0], x[1])):
            line = min(start, peak - limit) if trailing else floor
            if is_snap:
                breached |= e["equity"] <= line
                continue
            running += money(e)
            if trailing:
                if is_flow(e) and e["profit"] < 0:          # payout: move the peak down with it
                    peak = max(start, peak + money(e))
                else:
                    peak = max(peak, running)
        if trailing:
            floor = min(start, peak - limit)
        breached |= equity <= floor
        out["max"] = {"limit": limit, "floor": floor, "used": max(0.0, floor + limit - equity),
                      "breached": bool(breached), "mode": account["max_loss_mode"]}
    profit = sum(t["pnl"] for t in trades)
    if account["profit_target_pct"]:
        target = start * account["profit_target_pct"] / 100
        out["target"] = {"goal": target, "done": profit, "met": profit >= target}
    days = len({t["open_time"] // DAY for t in trades})
    out["days"] = {"done": days, "needed": account["min_days"] or 0}
    return out
