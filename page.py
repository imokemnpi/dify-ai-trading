"""The result page: one HTML file for each week (Monday-Friday in Japan), with its data inside, so it opens anywhere.

It only shows what was recorded; no AI is involved. The file is written again every hour and a new one starts on Monday.
How it looks is in page.html."""
import base64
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
CANDLES = {"M5": 1500, "M15": 500, "H1": 200, "H4": 200, "D1": 200}  # M5: one trading week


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
    signals = db.execute("""SELECT s.*, p.trader, o.ticket, o.lots, o.fill, o.exit, o.money, o.sl, o.kept, o.state AS order_state FROM signals s
        LEFT JOIN plans p ON p.id=s.plan_id LEFT JOIN orders o ON o.signal_id=s.id
        WHERE (s.created>=? AND s.created<?) OR (s.closed>=? AND s.closed<?) OR s.result IN ('waiting','entered') ORDER BY s.created""",
                         (start, end, start, end)).fetchall()
    done = db.execute("""SELECT s.closed, s.r, s.symbol, p.trader, o.money FROM signals s JOIN plans p ON p.id=s.plan_id LEFT JOIN orders o ON o.signal_id=s.id
        WHERE s.status='accepted' AND s.r IS NOT NULL ORDER BY s.closed""").fetchall()
    moves = {}
    for m in db.execute("SELECT * FROM moves WHERE status='done' ORDER BY id"):
        moves.setdefault(m["signal_id"], []).append({"at": stamp(m["created"]), **{k: m[k] for k in ("kind", "old", "new", "r", "reason")}})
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
                                          "ticket", "lots", "fill", "exit", "money", "sl", "kept")}, "moves": moves.get(r["id"], []),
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


def render(data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return TEMPLATE.read_text(encoding="utf-8").replace(MARK, text)


def write(data, now):
    """The whole page in one step, so nobody opens half a file."""
    target = FOLDER / name(week(now))
    temp = target.with_suffix(".part")
    temp.write_text(render(data), encoding="utf-8", newline="\n")
    temp.replace(target)
    return target.name


WRITER = {"name": "imokemnpi", "email": "291474639+imokemnpi@users.noreply.github.com"}  # without this GitHub shows the private address of the account


def public(file, sha):
    """What GitHub's "create or update a file" call takes. Anyone can read that page, so Muse's free text is left out."""
    data = json.loads((FOLDER / file).read_text(encoding="utf-8").split('id="data">', 1)[1].split("</script>", 1)[0])
    content = base64.b64encode(render({**data, "replies": [], "public": True}).encode()).decode()
    return {"committer": WRITER, "author": WRITER, "message": f"Update {file}", "branch": "main", "content": content, **({"sha": sha} if sha else {})}


SIDES, ENDS = {"buy": "買い", "sell": "売り"}, {"target": "利確", "stop": "損切り", "closed": "途中決済", "trail": "動かしたSLで決済"}
TRADERS = {"claude": "Claude", "codex": "ChatGPT"}
signed = lambda v, unit, digits=0: f"{v:+,.{digits}f}{unit}".replace("-", "−")


def daily(db, now):
    """The day that just ended in Japan, as a short text. During the day: today so far."""
    day = (now.astimezone(JST) - timedelta(hours=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    start, end = (t.astimezone(timezone.utc).isoformat() for t in (day, day + timedelta(days=1)))
    count = lambda sql: db.execute(sql, (start, end)).fetchone()[0]
    rows = db.execute("""SELECT s.symbol, s.action, s.result, s.r, s.closed, p.trader, o.money, o.ticket FROM signals s JOIN plans p ON p.id=s.plan_id
        LEFT JOIN orders o ON o.signal_id=s.id WHERE s.status='accepted' ORDER BY s.closed""").fetchall()
    name = lambda r: f"{r['symbol'].rstrip('#')} {SIDES[r['action']]}"
    ended = [r for r in rows if r["r"] is not None and r["closed"] < end]
    today = [r for r in ended if r["closed"] >= start]
    total = lambda part: signed(sum(r["r"] for r in part), "R", 2)
    wins = lambda part: f"{len(part)}戦{sum(r['r'] > 0 for r in part)}勝"
    money = [r["money"] for r in today if r["money"] is not None]
    orders_, skips = (count(f"SELECT COUNT(*) FROM signals WHERE created>=? AND created<? AND status='{state}'") for state in ("accepted", "skipped"))
    plans = count("SELECT COUNT(*) FROM plans WHERE created>=? AND created<?")
    lines = [f"📊 **{day:%m/%d}（{'月火水木金土日'[day.weekday()]}）のデモ売買**" + ("　途中まで" if now < day + timedelta(days=1) else ""),
             f"結果：{total(today)}" + (f" / {signed(sum(money), '円')}" if money else "") + f"　{wins(today)}" if today else "結果：決着した売買なし",
             f"museの注文 {orders_}件・見送り {skips}件"]
    lines += [f"・{name(r)} {ENDS.get(r['result'], '終了')} {signed(r['r'], 'R', 2)}（{TRADERS[r['trader']]}の方針）" for r in today[:15]]
    for result, title in (("entered", "保有中"), ("waiting", "約定待ち")):
        live = [name(r) for r in rows if r["result"] == result]
        lines += [f"{title}：" + "、".join(live)] if live else []
    if ended:
        lines.append(f"通算：{total(ended)}　{wins(ended)}（" + "、".join(f"{TRADERS[t]}の方針 {total([r for r in ended if r['trader'] == t])}" for t in TRADERS) + "）")
    return {"text": "\n".join(lines)[:1700], "active": int(bool(plans or orders_ or skips or today))}
