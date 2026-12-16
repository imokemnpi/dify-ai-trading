"""Orders on the MT4 DEMO account, through the trading EA FxAiTrader that runs in MT4 on this PC.

The only connection is a folder of small files (/trade): commands/ for the EA, receipts/ and report.tsv from it. The EA itself
refuses anything but a demo account, works out the lots from the money at risk and cleans up before the weekend.
The magic number says whose plan was used: 2601 Claude, 2602 ChatGPT. (The old system used the same two: never run both.)

Inside the container:  python /app/orders.py status | on | off | flat
  off: no new orders, what is open keeps its stop and target.   flat: off, and everything is cancelled or closed;
  the service asks MT4 again and again until nothing is open ("on" ends that).
"""
import os
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from secrets import token_hex

FOLDER = Path(os.environ.get("FX_TRADE_DIR", "/trade"))
MAGICS = {"claude": 2601, "codex": 2602}
RISK = 0.005  # of the balance, for one order
MIN_MINUTES = 15  # MT4's own expiry needs more than 11
REPORT_AGE, NO_ANSWER = timedelta(minutes=2), timedelta(minutes=12)  # the EA drops a command after 10 minutes
JST = timezone(timedelta(hours=9))
OPEN = "('sent','placed','filled')"
WHY = {"price_passed": "送る間に価格が通り過ぎた", "too_close_to_price": "今の価格に近すぎる", "stale_command": "MT4が受け取るのが遅すぎた",
       "stop_not_tighter": "SLは損失が減る方向にだけ動かせる", "not_filled": "まだ約定していない",
       "risk_too_small": "損切りが遠すぎて、最小ロットでも損失の上限を超える", "stop_on_wrong_side": "損切りの向きが逆"}


def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS orders(signal_id TEXT PRIMARY KEY, order_id TEXT NOT NULL UNIQUE, magic INTEGER NOT NULL,
        sent TEXT NOT NULL, state TEXT NOT NULL, ticket INTEGER, lots REAL, fill REAL, exit REAL, money REAL, error TEXT, asked TEXT)""")
    have = {c[1] for c in db.execute("PRAGMA table_info(orders)").fetchall()}
    for name in ("sl", "best", "kept"):  # the stop now, the best R so far, and R if nobody had touched the trade
        if name not in have:
            db.execute(f"ALTER TABLE orders ADD COLUMN {name} REAL")
    db.execute("""CREATE TABLE IF NOT EXISTS moves(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, signal_id TEXT NOT NULL, kind TEXT NOT NULL,
        old REAL, new REAL, price REAL, r REAL, reason TEXT NOT NULL, status TEXT NOT NULL, error TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL)")


def enabled(db):
    row = db.execute("SELECT value FROM settings WHERE key='orders'").fetchone()
    return bool(row) and row[0] == "on"


def flattening(db):
    row = db.execute("SELECT value FROM settings WHERE key='flat'").fetchone()
    return bool(row) and row[0] == "on"


def switch(db, value):
    """on | off | flat. Saved before anything is sent, so a failing close can never undo the stop."""
    save = "INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value"
    db.execute(save, ("orders", "on" if value == "on" else "off"))
    if value != "off":
        db.execute(save, ("flat", "on" if value == "flat" else "off"))
    if value == "flat":
        db.execute(f"UPDATE orders SET asked=NULL WHERE state IN {OPEN}")
    db.commit()


def utc(text):
    return datetime.fromtimestamp(int(text), timezone.utc) if int(text) > 0 else None


def report():
    """What the EA last wrote, or None. Its times are UTC."""
    try:
        lines = (FOLDER / "report.tsv").read_text(encoding="utf-8", errors="replace").splitlines()
        out = {"symbols": {}, "orders": []}
        for c in (line.split("\t") for line in lines):
            if c[0] == "account":
                out.update(mode=c[1], currency=c[2], balance=float(c[3]), at=utc(c[5]), version=float(c[7]), ready=c[8:10] == ["1", "1"])
            elif c[0] == "symbol":
                out["symbols"][c[1]] = {"bid": float(c[2]), "ask": float(c[3]), "gap": float(c[4]) * float(c[6]), "digits": int(c[5])}
            elif c[0] == "order":
                out["orders"].append({"live": c[1] == "live", "ticket": int(c[2]), "magic": int(c[3]), "comment": c[4], "type": int(c[5]),
                                      "lots": float(c[7]), "open": float(c[8]), "sl": float(c[9]), "closed": utc(c[12]), "close": float(c[13]),
                                      "money": round(sum(map(float, c[14:17])), 2)})
        return out if out.get("at") else None
    except (OSError, ValueError, IndexError):
        return None


def offline(seen, now):
    """Why no order can go out (None = it can)."""
    if not seen or now - seen["at"] > REPORT_AGE:
        return "MT4のEAから報告が来ていない"
    if seen["mode"] != "demo":
        return "デモ口座ではない"
    return None if seen["ready"] else "MT4が未接続か、自動売買がオフ"


def weekend(now):
    """The EA clears everything on Friday from 19:53 UTC; nothing new from a little before until the market is open again."""
    day = now.weekday()
    return (day == 4 and (now.hour, now.minute) >= (19, 30)) or day == 5 or (day == 6 and now.hour < 22)


def problems(signal, seen, now):
    """The reasons MT4 cannot take this signal, on top of the checks of signals.py."""
    why = offline(seen, now)
    bad = [why] if why else []
    if weekend(now):
        bad.append("週末前なので新しい注文は出さない")
    if signal["entry_type"] == "market":
        return bad + ["デモ注文では成行を使えない。確かめた後に入るなら、今の価格のすぐ近くに指値か逆指値を置く"]
    if datetime.fromisoformat(signal["expires"]) - now < timedelta(minutes=MIN_MINUTES):
        bad.append(f"有効な時間が{MIN_MINUTES}分より短い（方針の期限で短くなった場合も含む）")
    quote = (seen or {"symbols": {}})["symbols"].get(signal["symbol"])
    if not quote:
        return bad + ["MT4にこの銘柄の価格がない"]
    buy = signal["action"] == "buy"
    away = signal["entry"] - (quote["ask"] if buy else quote["bid"])
    if abs(away) <= quote["gap"] or (away < 0) != ((signal["entry_type"] == "limit") == buy):
        bad.append(f"MT4の今の価格（売値 {quote['bid']}／買値 {quote['ask']}）に対して、指値・逆指値の位置が逆か近すぎる")
    return bad


def prepare(db, signal, trader, seen, now):
    """Write the order down first. Returns the command, which is sent only after this is saved."""
    order = f"zj-{now:%m%dT%H%M}-{token_hex(3)}"  # MT4 keeps 31 characters of it as the comment
    db.execute("INSERT INTO orders(signal_id, order_id, magic, sent, state) VALUES(?,?,?,?,'sent')",
               (signal["id"], order, MAGICS[trader], now.isoformat()))
    expires = int(datetime.fromisoformat(signal["expires"]).timestamp())
    return order, "place", [MAGICS[trader], signal["symbol"], signal["action"], signal["entry"], signal["stop"], signal["target"],
                            round(seen["balance"] * RISK, 2), signal["entry_type"], expires, int(now.timestamp())]


def send(order, verb, cells):
    folder = FOLDER / "commands"
    name = f"{time.time_ns():020d}-{order}.{verb}"
    temp = folder / (name + ".tmp")
    temp.write_text("\t".join([verb, order, *map(str, cells)]) + "\n", encoding="ascii")
    temp.replace(folder / (name + ".txt"))


def fail(db, row, why):
    db.execute("UPDATE orders SET state='failed', error=? WHERE signal_id=?", (why, row["signal_id"]))
    db.execute("UPDATE signals SET status='rejected', result=NULL, problems=json_array(?) WHERE id=?",
               ("MT4が断った：" + why, row["signal_id"]))


def receipts(db):
    for path in sorted((FOLDER / "receipts").glob("*-zj-*.txt")):
        order, _, verb = path.name[:-4].partition("-")[2].rpartition(".")
        row = db.execute("SELECT * FROM orders WHERE order_id=?", (order,)).fetchone()
        try:
            cells = path.read_text(encoding="utf-8", errors="replace").strip().split("\t")
        except OSError:
            continue
        if row and verb == "place" and row["state"] == "sent":
            if cells[0] == "ok":
                db.execute("UPDATE orders SET state='placed', ticket=? WHERE order_id=?", (int(cells[1]), order))
            else:
                code = cells[1] if len(cells) > 1 else "error"
                fail(db, row, WHY.get(code, "エラー " + code))
        elif row and cells[0] == "error":  # a cancel or close that did not work: the next round asks again
            db.execute("UPDATE orders SET asked=NULL, error=? WHERE order_id=?", (" ".join(cells[1:])[:200], order))
        if row and verb in ("modify", "close"):
            code = cells[1] if len(cells) > 1 else ""
            answered(db, row["signal_id"], verb, None if cells[0] == "ok" else "もう決着していた" if cells[0] == "gone" else WHY.get(code, "エラー " + code))
        path.unlink(missing_ok=True)


def answered(db, signal_id, kind, why=None):
    """The end of a wish of muse to move a stop or to close."""
    db.execute("UPDATE moves SET status=?, error=? WHERE signal_id=? AND kind=? AND status='sent'", ("failed" if why else "done", why, signal_id, kind))


def follow(db, row, ticket, now):
    """What MT4 shows decides about wishes whose receipt was lost."""
    for move in db.execute("SELECT * FROM moves WHERE signal_id=? AND status='sent'", (row["signal_id"],)).fetchall():
        if move["kind"] == "modify" and abs(ticket["sl"] - move["new"]) < 1e-6:
            answered(db, row["signal_id"], "modify")
        elif not ticket["live"]:
            own = move["kind"] == "close" and "[" not in ticket["comment"]
            answered(db, row["signal_id"], move["kind"], None if own else "その前に決着した")
        elif now - datetime.fromisoformat(move["created"]) > NO_ANSWER:
            answered(db, row["signal_id"], move["kind"], "返事がなかった")


def story(db, signal_id):
    """What muse changed on this trade, one line each, and what would have been without it."""
    rows, out = db.execute("SELECT * FROM moves WHERE signal_id=? AND status='done' ORDER BY id", (signal_id,)).fetchall(), []
    for m in rows:
        what = f"SLを {m['old']} → {m['new']}" if m["kind"] == "modify" else "途中で決済"
        out.append(f"  - {datetime.fromisoformat(m['created']).astimezone(JST):%m/%d %H:%M} {what}（その時 {m['r']:+.2f}R）。理由：{m['reason']}")
    trade = db.execute("SELECT o.kept, s.r FROM orders o JOIN signals s ON s.id=o.signal_id WHERE o.signal_id=?", (signal_id,)).fetchone()
    if rows and trade["r"] is not None:
        out.append("  - 何もしなかった場合：" + (f"{trade['kept']:+.2f}R（5分足からの計算。実際は {trade['r']:+.2f}R）" if trade["kept"] is not None else "まだ決まっていない"))
    return out


def ask_out(db, row, now, verb="cancel"):
    """Cancel a pending order ("close" also closes a filled one). Asked again only when there was no answer."""
    if row["asked"] and now - datetime.fromisoformat(row["asked"]) < NO_ANSWER:
        return
    send(row["order_id"], verb, [row["magic"], int(now.timestamp())])
    db.execute("UPDATE orders SET asked=? WHERE signal_id=?", (now.isoformat(), row["signal_id"]))


def sync(db, now):
    """Bring the state of MT4 into the signals. The real fill and the real exit give R, so the spread is included."""
    receipts(db)
    seen = report()
    if not seen or now - seen["at"] > REPORT_AGE or seen["mode"] != "demo":
        return
    flat = flattening(db)
    for row in db.execute("SELECT o.*, s.action, s.entry, s.stop, s.target, s.expires FROM orders o JOIN signals s ON s.id=o.signal_id "
                          f"WHERE o.state IN {OPEN}").fetchall():
        mine = [t for t in seen["orders"] if t["magic"] == row["magic"] and
                (t["ticket"] == row["ticket"] if row["ticket"] else t["comment"].split("[")[0].strip() == row["order_id"])]
        ticket = next((t for t in mine if t["live"]), mine[0] if mine else None)
        if ticket is None:
            if row["state"] == "sent" and now - datetime.fromisoformat(row["sent"]) > NO_ANSWER:
                fail(db, row, "返事がなかった")
            continue
        follow(db, row, ticket, now)
        ended = (ticket["closed"] or now).isoformat()
        state, result, r, closed, fill, left, money = "placed", "waiting", None, None, None, None, None
        sl, best = ticket["sl"] or row["sl"], row["best"]
        if ticket["type"] > 1:  # a pending order
            if not ticket["live"]:
                state, result, closed = "gone", "expired", ended
            elif not flat and now >= datetime.fromisoformat(row["expires"]):
                ask_out(db, row, now)  # MT4's own expiry comes first; this is for when the broker refused one
        elif ticket["live"]:
            state, result, fill = "filled", "entered", ticket["open"]
            ahead = (ticket["close"] - fill) * (1 if row["action"] == "buy" else -1) / (abs(fill - row["stop"]) or abs(row["entry"] - row["stop"]))
            best = max(best or 0, round(ahead, 3))
        else:
            width = abs(row["entry"] - row["stop"])
            near = lambda level: abs(ticket["close"] - level) <= 0.05 * width
            state, closed, fill, left, money = "closed", ended, ticket["open"], ticket["close"], ticket["money"]
            moved = bool(sl) and abs(sl - row["stop"]) > 0.02 * width
            asked = db.execute("SELECT 1 FROM moves WHERE signal_id=? AND kind='close' AND status='done'", (row["signal_id"],)).fetchone()
            if "[sl]" in ticket["comment"] or not asked and "[tp]" not in ticket["comment"] and near(sl if moved else row["stop"]):
                result = "trail" if moved else "stop"
            else:
                result = "target" if "[tp]" in ticket["comment"] or not asked and near(row["target"]) else "closed"
            r = round((left - fill) * (1 if row["action"] == "buy" else -1) / (abs(fill - row["stop"]) or width), 2)
        db.execute("UPDATE orders SET state=?, ticket=?, lots=?, fill=?, exit=?, money=?, sl=?, best=? WHERE signal_id=?",
                   (state, ticket["ticket"], ticket["lots"], fill, left, money, sl, best, row["signal_id"]))
        db.execute("UPDATE signals SET result=?, r=?, closed=? WHERE id=?", (result, r, closed, row["signal_id"]))
        if flat and state in ("placed", "filled"):
            ask_out(db, row, now, "close")


def main(command):
    now = datetime.now(timezone.utc)
    with closing(sqlite3.connect(os.environ.get("FX_STRATEGY_DB", "/data/plans.sqlite3"), timeout=30)) as db, db:
        db.row_factory = sqlite3.Row
        table(db)
        seen = report()
        if command == "on":
            why = offline(seen, now)
            if why:
                sys.exit("オンにできません：" + why)
            switch(db, "on")
        elif command in ("off", "flat"):
            switch(db, command)
        elif command != "status":
            sys.exit(__doc__)
        print("デモ注文：" + ("オン" if enabled(db) else "オフ（記録だけ）"))
        if flattening(db):
            print("全部の取り消し・決済を依頼中。下に注文が残っていなければ完了")
        print("MT4：" + (offline(seen, now) or f"つながっている（デモ、残高 {seen['balance']:,.0f} {seen['currency']}）"))
        for r in db.execute(f"SELECT o.*, s.symbol, s.action FROM orders o JOIN signals s ON s.id=o.signal_id WHERE o.state IN {OPEN}"):
            print(f"- {r['symbol']} {r['action']} {r['state']} #{r['ticket']} {r['lots']}ロット")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1] if len(sys.argv) > 1 else "")
