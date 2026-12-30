"""Made-up data so you can try the app. Kept in a separate database (data/demo.db)."""
import random
import time

from .sync import ingest

DAY = 86400
SYMBOLS = {"EURUSD": (1.085, 0.001, 100000), "GBPUSD": (1.27, 0.0012, 100000), "XAUUSD": (2400, 3.0, 100)}


def load(db, now=None):
    rnd = random.Random(7)
    now = int(now or time.time())
    for login, start, kind, name in ((1000001, 50000, "funded", "Demo funded"),
                                     (1000002, 5000, "private", "Demo private")):
        ticket = login * 1000
        t0 = now - 90 * DAY
        deals = [dict(ticket=ticket, time=t0, type=2, profit=start)]
        balance = start
        for offset in range(1, 90):
            day = (t0 // DAY + offset) * DAY
            if (day // DAY + 3) % 7 >= 5:        # weekend
                continue
            clock, lost = day + 8 * 3600, False
            for _ in range(rnd.choice((0, 1, 1, 2, 2, 3, 3, 8))):
                symbol = rnd.choice(list(SYMBOLS))
                price, step, contract = SYMBOLS[symbol]
                quick = lost and rnd.random() < .4
                clock += rnd.randint(120, 600) if quick else rnd.randint(1200, 5000)
                if clock >= min(now, day + DAY - 3600):
                    break
                risk = balance * .004 * (1.9 if quick else 1)
                volume = max(0.01, round(risk / (2 * step * contract), 2))
                side = rnd.randint(0, 1)
                won = rnd.random() < (.3 if quick else .52)
                r = rnd.uniform(.5, 2.1) if won else -rnd.uniform(.5, 1.05)
                held = rnd.randint(300, 2400) if won else rnd.randint(900, 6000)
                sign = 1 if side == 0 else -1
                stop = 0 if rnd.random() < .08 else price - sign * 2 * step
                ticket += 1
                position = ticket
                profit = round(r * 2 * step * contract * volume, 2)
                commission = -round(volume * 3.5, 2)
                deals.append(dict(ticket=ticket, position_id=position, time=clock, type=side, entry=0,
                                  symbol=symbol, volume=volume, price=price, commission=commission,
                                  sl=round(stop, 5), risk=2 * step * contract * volume if stop else 0))
                clock = min(now - 1, clock + held)
                ticket += 1
                deals.append(dict(ticket=ticket, position_id=position, time=clock, type=1 - side,
                                  entry=1, symbol=symbol, volume=volume,
                                  price=round(price + sign * r * 2 * step, 5),
                                  profit=profit, commission=commission))
                balance += profit + 2 * commission
                lost = profit < 0
            if offset == 60 and balance > start:
                ticket += 1
                payout = round((balance - start) * .8 + 1, 2)
                deals.append(dict(ticket=ticket, time=day + DAY - 60, type=2, profit=-payout))
                balance -= payout
        ingest(db, {"account": dict(login=login, server="Demo-Server", broker="Demo broker", name=name,
                                    currency="USD", server_time=now, balance=round(balance, 2),
                                    equity=round(balance, 2)), "deals": deals})
        with db.connect() as c:
            funded = kind == "funded"
            c.execute("UPDATE accounts SET kind=?, daily_loss_pct=?, max_loss_pct=?, profit_target_pct=?,"
                      " min_days=? WHERE id=?",
                      (kind, 5 if funded else None, 10 if funded else None, 8 if funded else None,
                       10 if funded else None, f"{login}@Demo-Server"))
