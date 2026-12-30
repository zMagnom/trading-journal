"""Validate and store a payload from the MT5 sync EA. Re-sending the same data is harmless."""
import math
import time


def _num(v, default=0.0):
    f = float(default if v is None else v)
    if not math.isfinite(f):
        raise ValueError("non-finite number")
    return f


def ingest(db, payload):
    a = payload["account"]
    login, server = str(int(a["login"])), str(a["server"])[:100]
    account_id = f"{login}@{server}"
    server_time = int(a["server_time"])
    balance, equity = _num(a["balance"]), _num(a["equity"])
    deals = [(account_id, int(d["ticket"]), int(d.get("position_id", 0)), int(d["time"]),
              int(d["type"]), int(d.get("entry", 0)), str(d.get("symbol", ""))[:40],
              _num(d.get("volume")), _num(d.get("price")), _num(d.get("profit")),
              _num(d.get("commission")), _num(d.get("swap")), _num(d.get("fee")),
              _num(d.get("sl")), _num(d.get("tp")), _num(d.get("risk")),
              str(d.get("comment", ""))[:120]) for d in payload.get("deals", [])]
    with db.connect() as c:
        c.execute("INSERT OR IGNORE INTO accounts(id, login, server) VALUES(?,?,?)",
                  (account_id, login, server))
        c.execute("UPDATE accounts SET broker=?, name=?, currency=?, balance=?, equity=?,"
                  " server_time=?, synced_at=? WHERE id=?",
                  (str(a.get("broker", ""))[:100], str(a.get("name", ""))[:100],
                   str(a.get("currency", ""))[:10], balance, equity, server_time,
                   int(time.time()), account_id))
        c.executemany("INSERT OR REPLACE INTO deals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", deals)
        # One snapshot per minute, keeping the LOWEST equity seen (matters for drawdown rules).
        minute = server_time - server_time % 60
        c.execute("INSERT INTO equity VALUES(?,?,?,?) ON CONFLICT(account_id,time) DO UPDATE SET"
                  " balance=excluded.balance, equity=MIN(equity, excluded.equity)",
                  (account_id, minute, balance, equity))
    return {"ok": True, "account": account_id, "deals": len(deals)}
