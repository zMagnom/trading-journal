"""Run:  python -m unittest discover tests"""
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import server  # noqa: E402
from journal import analytics, demo  # noqa: E402
from journal.db import Database  # noqa: E402


def deal(ticket, time, type_, entry=0, volume=1.0, price=1.0, profit=0.0, position=1, **kw):
    return dict(account_id="a", ticket=ticket, position_id=position, time=time, type=type_, entry=entry,
                symbol="EURUSD", volume=volume, price=price, profit=profit, commission=0.0, swap=0.0,
                fee=0.0, sl=0.0, tp=0.0, risk=0.0, **kw)


class Maths(unittest.TestCase):
    def test_partial_close_is_one_trade(self):
        done, open_ = analytics.build_trades([
            deal(1, 1, 0, volume=2, price=10), deal(2, 2, 1, 1, volume=1, price=11, profit=100),
            deal(3, 3, 1, 1, volume=1, price=13, profit=300)])
        self.assertEqual((len(done), len(open_)), (1, 0))
        self.assertEqual((done[0]["pnl"], done[0]["exit_price"]), (400, 12))

    def test_netting_reversal(self):
        done, open_ = analytics.build_trades([
            deal(1, 1, 0, volume=1), deal(2, 2, 1, 2, volume=3, profit=50)])
        self.assertEqual((done[0]["pnl"], open_[0]["side"], open_[0]["volume"]), (50, "sell", 2))

    def test_growth_ignores_cash_flows(self):
        p = analytics.performance([
            deal(1, 1, 2, profit=1000), deal(2, 2, 1, 1, profit=100), deal(3, 3, 2, profit=-600),
            deal(4, 4, 1, 1, profit=50)])
        self.assertAlmostEqual(p["growth"], 21.0)          # 1.10 * 1.10
        self.assertEqual((p["max_drawdown"], p["withdrawals"]), (0, 600))

    def account(self, **kw):
        base = dict(start_balance=None, server_time=200000, balance=9400, equity=9400,
                    daily_loss_pct=5, max_loss_pct=10, max_loss_mode="static",
                    profit_target_pct=8, min_days=0)
        return {**base, **kw}

    def test_daily_limit_uses_lowest_equity(self):
        deals = [deal(1, 1, 2, profit=10000), deal(2, 180000, 1, 1, profit=-600)]
        s = analytics.prop_status(self.account(), deals, [{"time": 190000, "equity": 9400}], [])
        self.assertTrue(s["daily"]["breached"])
        self.assertFalse(s["max"]["breached"])

    def test_trailing_floor_survives_payout(self):
        deals = [deal(1, 1, 2, profit=10000), deal(2, 2, 1, 1, profit=2000), deal(3, 3, 2, profit=-2000)]
        acct = self.account(max_loss_mode="trailing", balance=10000, equity=10000)
        s = analytics.prop_status(acct, deals, [], [])
        self.assertFalse(s["max"]["breached"])
        self.assertEqual(s["max"]["floor"], 9000)

    def test_quick_reentry_flag(self):
        done, _ = analytics.build_trades([
            deal(1, 0, 0), deal(2, 60, 1, 1, profit=-10), deal(3, 120, 0, position=2),
            deal(4, 200, 1, 1, profit=5, position=2)])
        flags = {f["key"]: f["count"] for f in analytics.behavior(done)}
        self.assertEqual(flags["revenge"], 1)


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.db = Database(Path(cls.dir.name) / "t.db")
        cls.srv = server.make_server(cls.db, "secret", 0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.dir.cleanup()

    def call(self, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, headers=headers or {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_sync_auth_and_repeat(self):
        payload = {"account": dict(login=5, server="S", currency="USD", balance=1000, equity=1000,
                                   server_time=100), "deals": [dict(ticket=1, time=1, type=2, profit=1000)]}
        self.assertEqual(self.call("/api/sync", payload, {"X-Sync-Token": "no"})[0], 401)
        for _ in range(2):
            self.assertEqual(self.call("/api/sync", payload, {"X-Sync-Token": "secret"})[0], 200)
        self.assertEqual(len(self.db.rows("SELECT * FROM deals WHERE account_id='5@S'")), 1)

    def test_cross_site_and_foreign_host_refused(self):
        self.assertEqual(self.call("/api/account", {"id": "x"})[0], 403)
        self.assertEqual(self.call("/api/report", headers={"Host": "evil.example"})[0], 403)

    def test_demo_report(self):
        demo.load(self.db)
        status, body = self.call("/api/report?account=all")
        r = json.loads(body)
        self.assertEqual(status, 200)
        self.assertGreater(r["stats"]["trades"], 50)
        self.assertEqual(len(r["props"]), 1)
        self.assertEqual(self.call("/api/report?from=1")[0], 200)
        self.assertEqual(self.call("/api/export.csv")[0], 200)


if __name__ == "__main__":
    unittest.main()
