"""The result page: one HTML file for each week (Monday-Friday in Japan), with its data inside, so it opens anywhere.

It only shows what was recorded; no AI is involved. The file is written again every hour and a new one starts on Monday.
How it looks is in page.html."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import meetings
import orders

FOLDER = Path(os.environ.get("FX_PAGE_DIR", "/pages"))
TEMPLATE = Path(__file__).with_name("page.html")
MARK = "__FX_DATA__"
JST = timezone(timedelta(hours=9))
CANDLES = {"M15": 500, "H1": 130}


def week(now):
    """Monday 0:00 in Japan. Saturday and Sunday belong to the week that just ended."""
    local = now.astimezone(JST)
    return (local - timedelta(days=local.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)


def name(monday):
    return f"FX-Trade-{monday:%Y-%m%d}-{monday + timedelta(days=4):%m%d}.HTML"


def stamp(text):
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp() * 1000) if text else None


def candles(chart):
    return {frame: [[stamp(b["open_time"]), b["open"], b["high"], b["low"], b["close"]] for b in reversed(chart["bars"].get(frame, [])[:count])]
            for frame, count in CANDLES.items()}


def collect(db, charts, symbols, now):
    """Everything on the page. charts may be empty: then only the candles are missing. Totals count from the first trade on."""
    monday = week(now)
    start, end = (t.astimezone(timezone.utc).isoformat() for t in (monday, monday + timedelta(days=7)))
    within = lambda table, order="created": db.execute(f"SELECT * FROM {table} WHERE created>=? AND created<? ORDER BY {order}", (start, end)).fetchall()
    signals = db.execute("""SELECT s.*, p.trader, o.ticket, o.lots, o.fill, o.exit, o.money, o.state AS order_state FROM signals s
        LEFT JOIN plans p ON p.id=s.plan_id LEFT JOIN orders o ON o.signal_id=s.id
        WHERE (s.created>=? AND s.created<?) OR (s.closed>=? AND s.closed<?) OR s.result IN ('waiting','entered') ORDER BY s.created""",
                         (start, end, start, end)).fetchall()
    done = db.execute("""SELECT s.closed, s.r, s.symbol, p.trader, o.money FROM signals s JOIN plans p ON p.id=s.plan_id LEFT JOIN orders o ON o.signal_id=s.id
        WHERE s.status='accepted' AND s.r IS NOT NULL ORDER BY s.closed""").fetchall()
    seen = orders.report()
    back = name(monday - timedelta(days=7))
    return {
        "made": stamp(now.isoformat()), "from": f"{monday:%Y/%m/%d}", "to": f"{monday + timedelta(days=4):%m/%d}", "start": stamp(start),
        "back": back if (FOLDER / back).is_file() else None, "symbols": list(symbols),
        "bars": {c["symbol"]: candles(c) for c in charts if c["symbol"] in symbols},
        "account": {"balance": seen["balance"], "currency": seen["currency"], "at": stamp(seen["at"].isoformat())} if seen and seen["mode"] == "demo" else None,
        "ordering": orders.enabled(db),
        "done": [{"at": stamp(r["closed"]), "r": r["r"], "symbol": r["symbol"], "trader": r["trader"], "money": r["money"]} for r in done],
        "signals": [{**{k: r[k] for k in ("id", "symbol", "action", "entry", "stop", "target", "reason", "price", "status", "result", "r", "trader",
                                          "ticket", "lots", "fill", "exit", "money")},
                     "kind": r["entry_type"], "plan": r["plan_id"], "problems": json.loads(r["problems"]),
                     "at": stamp(r["created"]), "closed": stamp(r["closed"])} for r in signals],
        "plans": [{"id": r["id"], "symbol": r["symbol"], "trader": r["trader"], "at": stamp(r["created"]), "until": stamp(r["expires"]),
                   "price": r["price"], "ok": r["status"] == "ok", "problems": json.loads(r["problems"]), **json.loads(r["plan"])} for r in within("plans")],
        "reviews": [{"symbol": r["symbol"], "author": r["author"], "at": stamp(r["created"]), "text": r["assessment"],
                     "lessons": json.loads(r["lessons"])} for r in within("reviews", "id")],
        "rules": [{"text": r["text"], "evidence": r["evidence"], "state": r["state"], "at": stamp(r["changed"]), "votes": json.loads(r["votes"])}
                  for r in db.execute("SELECT * FROM rules ORDER BY CASE state WHEN 'adopt' THEN 0 WHEN 'hold' THEN 1 ELSE 2 END, changed DESC LIMIT 60")],
        "counted": len(meetings.decided(db, meetings.last(db))), "needed": meetings.TRADES,
        "replies": [{"at": stamp(r["created"]), "kind": r["kind"], "text": r["text"]} for r in within("replies", "id")],
    }


def write(data, now):
    """The whole page in one step, so nobody opens half a file."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    target = FOLDER / name(week(now))
    temp = target.with_suffix(".part")
    temp.write_text(TEMPLATE.read_text(encoding="utf-8").replace(MARK, text), encoding="utf-8", newline="\n")
    temp.replace(target)
    return target.name
