"""Trading journal server. Standard library only.  Run:  python server.py  [--demo]"""
import argparse
import base64
import csv
import hmac
import io
import json
import logging
import os
import re
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from journal import analytics, demo
from journal.db import Database
from journal.paths import RESOURCES, data_dir
from journal.sync import ingest

STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
MAX_BODY = 12 * 1024 * 1024
MAGIC = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"RIFF": "image/webp"}
log = logging.getLogger("journal")


def load_token(folder):
    path = Path(folder) / "token.txt"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_urlsafe(32))
    return path.read_text().strip()


def dataset(db, account):
    """Deals and account rows for the chosen scope: one account id, or every active account."""
    accounts = db.rows("SELECT * FROM accounts ORDER BY id")
    if account and account != "all":
        chosen = [a for a in accounts if a["id"] == account]
    else:
        chosen = [a for a in accounts if a["active"]]
    deals = []
    for a in chosen:
        deals += db.rows("SELECT * FROM deals WHERE account_id=?", (a["id"],))
    return accounts, chosen, deals


def combined_performance(chosen, deals):
    """Pool several accounts as one pot of capital (only meaningful within one currency)."""
    if len({a["currency"] for a in chosen}) > 1:
        return None
    return analytics.performance(deals)


def report(db, account, start=None, end=None):
    accounts, chosen, deals = dataset(db, account)
    trades, open_trades = analytics.build_trades(deals)
    notes = {(n["account_id"], n["trade_id"]): n for n in db.rows("SELECT * FROM notes")}
    for t in trades + open_trades:
        n = notes.get((t["account_id"], t["id"]), {})
        t.update({k: n.get(k, "") for k in ("setup", "tags", "emotion", "note")})
        t["rating"] = n.get("rating", 0)
    in_range = [t for t in trades
                if (start is None or t["close_time"] >= start) and (end is None or t["close_time"] < end)]
    period = [d for d in deals if (end is None or d["time"] < end)]
    mixed = len({a["currency"] for a in chosen}) > 1
    perf = None if mixed else combined_performance(chosen, period)
    if perf and start is not None:
        perf = slice_performance(perf, period, start)
    props = []
    for a in chosen:
        if a["kind"] in ("funded", "challenge"):
            snaps = db.rows("SELECT time, equity FROM equity WHERE account_id=?", (a["id"],))
            mine = [d for d in deals if d["account_id"] == a["id"]]
            status = analytics.prop_status(a, mine, snaps,
                                           [t for t in trades if t["account_id"] == a["id"]])
            props.append({"account": a, "status": status})
    days = {}
    for t in in_range:
        d = days.setdefault(t["close_time"] // 86400 * 86400, [0.0, 0])
        d[0] += t["pnl"]
        d[1] += 1
    weekdays = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
    return {
        "accounts": accounts, "mixed_currency": mixed,
        "currency": "" if mixed or not chosen else chosen[0]["currency"],
        "stats": analytics.stats(in_range), "performance": perf,
        "days": [{"time": k, "pnl": v[0], "trades": v[1]} for k, v in sorted(days.items())],
        "by_symbol": analytics.breakdown(in_range, lambda t: t["symbol"]),
        "by_setup": analytics.breakdown(in_range, lambda t: t["setup"] or "Untagged"),
        "by_weekday": sorted(analytics.breakdown(
            in_range, lambda t: weekdays[(t["open_time"] // 86400 + 3) % 7]),
            key=lambda r: weekdays.index(r["label"])),
        "by_hour": sorted(analytics.breakdown(
            in_range, lambda t: f"{t['open_time'] % 86400 // 3600:02d}"), key=lambda r: r["label"]),
        "behavior": analytics.behavior(in_range), "props": props,
        "trades": in_range[::-1], "open": open_trades,
    }


def slice_performance(full, deals, start):
    """Restate growth and drawdown from the start of the chosen date range."""
    before = [p for p in full["curve"] if p["time"] < start]
    base = 1 + (before[-1]["growth"] / 100 if before else 0)
    curve, peak, dd = [], 1.0, 0.0
    for p in full["curve"]:
        if p["time"] >= start:
            idx = (1 + p["growth"] / 100) / base if base else 0
            peak = max(peak, idx)
            dd = max(dd, 1 - idx / peak)
            curve.append({**p, "growth": (idx - 1) * 100})
    flows = [analytics.money(d) for d in deals if d["time"] >= start and analytics.is_flow(d)]
    return {"growth": curve[-1]["growth"] if curve else 0.0, "max_drawdown": dd * 100,
            "deposits": sum(f for f in flows if f > 0),
            "withdrawals": -sum(f for f in flows if f < 0), "curve": curve}


def export_csv(trades):
    out = io.StringIO()
    cols = ["account_id", "id", "symbol", "side", "volume", "open_time", "close_time", "entry_price",
            "exit_price", "pnl", "r", "setup", "tags", "emotion", "rating", "note"]
    w = csv.writer(out)
    w.writerow(cols)
    for t in trades:
        # stop spreadsheet programs from treating typed text as a formula
        w.writerow(["'" + v if isinstance(v, str) and v[:1] in "=+-@" else v
                    for v in (t[c] for c in cols)])
    return out.getvalue().encode("utf-8-sig")


class Handler(BaseHTTPRequestHandler):
    db: Database
    token: str
    server_version = "Journal"

    def log_message(self, fmt, *args):
        log.debug(fmt, *args)

    def send(self, status, body, ctype="application/json", extra=None):
        if not isinstance(body, bytes):
            body = json.dumps(body, allow_nan=False).encode()
        self.send_response(status)
        headers = {"Content-Type": ctype, "Content-Length": str(len(body)),
                   "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                   "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' "
                                              "'unsafe-inline'; frame-ancestors 'none'",
                   **(extra or {})}
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def local_host(self):
        """Refuse other Host names, which blocks DNS-rebinding attacks from web pages."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        return host in ("127.0.0.1", "localhost")

    def do_GET(self):
        self.handle_safely(self.get)

    def do_POST(self):
        self.handle_safely(self.post)

    def handle_safely(self, fn):
        try:
            if not self.local_host():
                return self.send(403, {"error": "Open the journal at http://127.0.0.1"})
            fn(urlparse(self.path))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            self.send(400, {"error": f"Bad request: {e}"})
        except Exception:
            log.exception("request failed")
            self.send(500, {"error": "Server error, see the console window"})

    def get(self, url):
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        span = [int(q[k]) if q.get(k) else None for k in ("from", "to")]
        if url.path in STATIC:
            name, ctype = STATIC[url.path]
            return self.send(200, (RESOURCES / "static" / name).read_bytes(), ctype + "; charset=utf-8")
        if url.path == "/api/report":
            return self.send(200, report(self.db, q.get("account"), *span))
        if url.path == "/api/export.csv":
            body = export_csv(report(self.db, q.get("account"), *span)["trades"])
            return self.send(200, body, "text/csv",
                             {"Content-Disposition": "attachment; filename=trades.csv"})
        if url.path == "/api/shots":
            return self.send(200, self.db.rows(
                "SELECT id FROM shots WHERE account_id=? AND trade_id=?",
                (q["account"], int(q["trade"]))))
        if m := re.fullmatch(r"/api/shot/(\d+)", url.path):
            rows = self.db.rows("SELECT mime, data FROM shots WHERE id=?", (int(m[1]),))
            if rows:
                return self.send(200, rows[0]["data"], rows[0]["mime"])
        self.send(404, {"error": "Not found"})

    def post(self, url):
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            return self.send(413, {"error": "Empty or too large"})
        raw = self.rfile.read(length)
        if url.path == "/api/sync":
            given = self.headers.get("X-Sync-Token", "")
            if not hmac.compare_digest(given.encode(), self.token.encode()):
                return self.send(401, {"error": "Wrong sync token"})
            body = json.loads(raw.rstrip(b"\x00"))
            return self.send(200, ingest(self.db, body))
        # Browsers cannot add this header cross-site without permission we never grant.
        if self.headers.get("X-Journal") != "1":
            return self.send(403, {"error": "Forbidden"})
        b = json.loads(raw)
        if url.path == "/api/note":
            rating = max(0, min(5, int(b.get("rating") or 0)))
            text = [str(b.get(k, ""))[:n] for k, n in
                    (("setup", 60), ("tags", 200), ("emotion", 40), ("note", 5000))]
            with self.db.connect() as c:
                c.execute("INSERT OR REPLACE INTO notes(account_id,trade_id,setup,tags,emotion,note,rating)"
                          " VALUES(?,?,?,?,?,?,?)", (b["account_id"], int(b["id"]), *text, rating))
        elif url.path == "/api/shot":
            data = base64.b64decode(b["data"], validate=True)
            mime = next((m for sig, m in MAGIC.items() if data.startswith(sig)), None)
            if not mime:
                return self.send(400, {"error": "Use a PNG, JPEG or WebP image"})
            with self.db.connect() as c:
                c.execute("INSERT INTO shots(account_id,trade_id,mime,data) VALUES(?,?,?,?)",
                          (b["account_id"], int(b["id"]), mime, data))
        elif url.path == "/api/account":
            def opt(key, cast=float):
                v = b.get(key)
                if v in (None, ""):
                    return None
                v = cast(v)
                if not 0 <= v < 1e12:
                    raise ValueError(f"{key} is out of range")
                return v
            if b["kind"] not in ("private", "funded", "challenge"):
                raise ValueError("unknown account type")
            mode = "trailing" if b.get("max_loss_mode") == "trailing" else "static"
            with self.db.connect() as c:
                c.execute("UPDATE accounts SET kind=?, active=?, daily_loss_pct=?, max_loss_pct=?,"
                          " max_loss_mode=?, profit_target_pct=?, min_days=?, start_balance=? WHERE id=?",
                          (b["kind"], int(bool(b.get("active"))), opt("daily_loss_pct"),
                           opt("max_loss_pct"), mode, opt("profit_target_pct"), opt("min_days", int),
                           opt("start_balance"), b["id"]))
        else:
            return self.send(404, {"error": "Not found"})
        self.send(200, {"ok": True})


def make_server(db, token, port):
    handler = type("Bound", (Handler,), {"db": db, "token": token})
    # On Windows, address reuse would let a second copy share the port, so turn it off there.
    cls = type("Server", (ThreadingHTTPServer,), {"allow_reuse_address": os.name != "nt"})
    return cls(("127.0.0.1", port), handler)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=80, help="MT5 can only send to port 80 (default)")
    p.add_argument("--demo", action="store_true", help="use made-up data in data/demo.db")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    data = data_dir()
    db = Database(data / ("demo.db" if args.demo else "journal.db"))
    if args.demo and not db.rows("SELECT 1 FROM accounts"):
        demo.load(db)
    token = load_token(data)
    try:
        server = make_server(db, token, args.port)
    except OSError as e:
        raise SystemExit(f"Cannot open port {args.port}: {e}\nSee 'Port 80 is busy' in README.md")
    print(f"Journal:    http://127.0.0.1{'' if args.port == 80 else ':' + str(args.port)}")
    print(f"Sync token: {token}\nPress Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
