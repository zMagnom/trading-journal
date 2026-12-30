"""SQLite storage. One file in data/, safe to back up by copying while the server is stopped."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts(
  id TEXT PRIMARY KEY, login TEXT, server TEXT, broker TEXT, name TEXT, currency TEXT,
  kind TEXT DEFAULT 'private', active INTEGER DEFAULT 1,
  daily_loss_pct REAL, max_loss_pct REAL, max_loss_mode TEXT DEFAULT 'static',
  profit_target_pct REAL, min_days INTEGER, start_balance REAL,
  balance REAL, equity REAL, server_time INTEGER, synced_at INTEGER);
CREATE TABLE IF NOT EXISTS deals(
  account_id TEXT, ticket INTEGER, position_id INTEGER, time INTEGER, type INTEGER, entry INTEGER,
  symbol TEXT, volume REAL, price REAL, profit REAL, commission REAL, swap REAL, fee REAL,
  sl REAL, tp REAL, risk REAL, comment TEXT, PRIMARY KEY(account_id, ticket));
CREATE TABLE IF NOT EXISTS equity(
  account_id TEXT, time INTEGER, balance REAL, equity REAL, PRIMARY KEY(account_id, time));
CREATE TABLE IF NOT EXISTS notes(
  account_id TEXT, trade_id INTEGER, setup TEXT DEFAULT '', tags TEXT DEFAULT '',
  emotion TEXT DEFAULT '', rating INTEGER DEFAULT 0, note TEXT DEFAULT '',
  PRIMARY KEY(account_id, trade_id));
CREATE TABLE IF NOT EXISTS shots(
  id INTEGER PRIMARY KEY, account_id TEXT, trade_id INTEGER, mime TEXT, data BLOB);
"""


class Database:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=15)
        c.row_factory = sqlite3.Row
        try:
            with c:  # commits on success, rolls back on error
                yield c
        finally:
            c.close()

    def rows(self, sql, args=()):
        with self.connect() as c:
            return [dict(r) for r in c.execute(sql, args)]
