"""Looking after open positions: muse may move a stop or close early, within limits that are checked here.

A stop moves only to the side where less is lost; when to move it, and when to close early, is up to muse
(the user wants it to be able to make mistakes). R always counts from the first stop, so the numbers stay comparable. What the trade would have
done without any of this is worked out later from the 5-minute candles ("kept"), so the AIs can judge whether it helped."""
import json
from datetime import datetime

import indicators
import orders
import signals

NEEDS_EA = 1.004  # the first version that can move a stop
WORDS = {"buy": "買い", "sell": "売り"}
AGAINST = {"buy": "sell_only", "sell": "buy_only"}


def held(db, now):
    """The open positions. MT4 answers a moment before its next report shows the change, so for a short time its answer counts."""
    rows = [dict(r) for r in db.execute("""SELECT o.*, s.symbol, s.action, s.entry, s.stop, s.target, s.reason, s.plan_id, p.trader FROM orders o
        JOIN signals s ON s.id=o.signal_id JOIN plans p ON p.id=s.plan_id WHERE o.state='filled' ORDER BY o.sent""").fetchall()]
    fresh = db.execute("SELECT * FROM moves WHERE status='done' AND created>? ORDER BY id", ((now - orders.REPORT_AGE).isoformat(),)).fetchall()
    for row in rows:
        row["sl"] = row["sl"] or row["stop"]
        for move in (m for m in fresh if m["signal_id"] == row["signal_id"] and m["kind"] == "modify"):
            row["sl"] = (max if row["action"] == "buy" else min)(row["sl"], move["new"])
    gone = {m["signal_id"] for m in fresh if m["kind"] == "close"}
    return [r for r in rows if r["signal_id"] not in gone]


def live(row, seen):
    return next((t for t in (seen or {"orders": []})["orders"] if t["live"] and t["ticket"] == row["ticket"]), None)


def gain(row, price):
    return (price - row["fill"]) * (1 if row["action"] == "buy" else -1) / abs(row["fill"] - row["stop"])


def broken(db, row, chart, price, now):
    """Why the plan behind this position no longer holds (empty = it does)."""
    plan = db.execute("SELECT * FROM plans WHERE id=?", (row["plan_id"],)).fetchone()
    if signals.invalidated({"created": plan["created"], "plan": json.loads(plan["plan"])}, chart, price):
        return "方針のやめる条件が成立している"
    newest = db.execute("SELECT * FROM plans WHERE symbol=? AND trader=? AND status='ok' ORDER BY created DESC LIMIT 1",
                        (row["symbol"], row["trader"])).fetchone()
    if newest["created"] > plan["created"] and newest["expires"] > now.isoformat() and json.loads(newest["plan"])["stance"] == AGAINST[row["action"]]:
        return f"{signals.NAMES[row['trader']]}の新しい方針 `{newest['id']}` が、反対の向きだけに変わった"
    return ""


def room(row, quote):
    """(the stop now, the last price a new stop may come close to)."""
    return row["sl"] or row["stop"], quote["bid"] - quote["gap"] if row["action"] == "buy" else quote["ask"] + quote["gap"]


def widths(row, price, chart):
    """How far the stop and the target are, measured by how much the price moves in one candle."""
    pip, found = signals.PIPS[row["symbol"]], []
    for frame in ("M15", "H1"):
        size = indicators.atr(chart["bars"][frame][::-1])[-1]
        if size:
            found.append(f"{frame}のATR {size / pip:.1f}pipsの {abs(price - row['sl']) / size:.1f}倍と {abs(row['target'] - price) / size:.1f}倍")
    return [f"- 今の価格からSLまで {abs(price - row['sl']) / pip:.1f}pips、利確まで {abs(row['target'] - price) / pip:.1f}pips（" + "、".join(found) + "）"] if found else []


def waiting(db, row):
    return db.execute("SELECT 1 FROM moves WHERE signal_id=? AND status='sent'", (row["signal_id"],)).fetchone()


def show(db, charts, seen, now):
    """charts: {symbol: (chart, price) or None}. What muse reads before it decides."""
    rows, why = held(db, now), orders.offline(seen, now)
    out = [f"## 保有ポジション {len(rows)}件（デモ口座）"]
    if why:
        out.append(f"**今は動かせない：{why}。下の数字は古いことがある。**")
    for row in rows:
        ticket, quote, known = live(row, seen), (seen or {"symbols": {}})["symbols"].get(row["symbol"]), charts.get(row["symbol"])
        out += [f"### {row['symbol']} {WORDS[row['action']]} `{row['signal_id']}`（#{row['ticket']}、{signals.NAMES[row['trader']]}の方針 `{row['plan_id']}`）",
                f"- 入った価格 {row['fill']}、最初のSL {row['stop']}、**今のSL {row['sl'] or row['stop']}**、利確 {row['target']}"]
        if ticket:
            out.append(f"- 今の価格 {ticket['close']}、含み損益 {gain(row, ticket['close']):+.2f}R（{ticket['money']:+,.0f} {seen['currency']}）、"
                       f"これまでの最高 {row['best'] or 0:+.2f}R")
            out += widths(row, ticket["close"], known[0]) if known else []
        out += [f"- 入った理由：{row['reason']}", *orders.story(db, row["signal_id"])]
        if waiting(db, row):
            out.append("- 前の指示の返事を待っている。今は何も送らない")
            continue
        if quote:
            now_at, last = room(row, quote)
            free = last > now_at if row["action"] == "buy" else last < now_at
            out.append(f"- SL：動かせる。今の {now_at} より有利で、{last:.{quote['digits']}f} の手前まで" if free else "- SL：今は動かせる幅がない")
        why_out = broken(db, row, *known, now) if known else None
        out.append("- 途中決済：できる。方針は" + ("、相場データを読めず確かめられない" if why_out is None else f"**崩れた（{why_out}）**" if why_out else "崩れていない"))
    return {"text": "\n".join(out if rows else [*out, "見直すものはありません。"]), "count": len(rows)}


def problems(db, row, kind, stop, known, seen, now):
    """The reasons this wish is refused (empty = allowed). known: the stop muse read before it decided. Two runs of muse can overlap,
    and then the second one must not act on what it read before the first one moved the stop."""
    why, quote = orders.offline(seen, now), (seen or {"symbols": {}})["symbols"].get(row["symbol"])
    if why:
        return [why]
    if orders.flattening(db):
        return ["全部の決済を依頼中"]
    if waiting(db, row):
        return ["前の指示の返事を待っている"]
    if not live(row, seen) or not quote:
        return ["MT4にこのポジションが見つからない（決着したばかりかもしれない）"]
    if abs(known - (row["sl"] or row["stop"])) > 0.5 * 10 ** -quote["digits"]:
        return [f"読んだ後にSLが変わっている（読んだSL {known}、今のSL {row['sl'] or row['stop']}）。下の今の状態を読んで、決め直す"]
    if kind == "close":
        return []
    bad, buy, (now_at, last) = [], row["action"] == "buy", room(row, quote)
    if seen["version"] < NEEDS_EA:
        bad.append("MT4のEAが古く、SLを動かせない（ぽがEAを入れ替えるまで待つ）")
    if stop <= now_at if buy else stop >= now_at:
        bad.append(f"SLは損失が減る方向にだけ動かせる（今のSL {now_at}）")
    if stop >= last if buy else stop <= last:
        bad.append(f"今の価格に近すぎるか、通り過ぎている（{last:.{quote['digits']}f} の手前まで）")
    return bad


def request(db, body, seen, now):
    """Write one wish down. Returns what muse is told, and the command when it is allowed."""
    kind, stop, reason = {"move": "modify", "close": "close"}.get(body.get("action")), body.get("stop"), body.get("reason")
    if not kind or not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 2000:
        return {"error": "move と close には reason（5〜2000字）が必要"}
    if kind == "modify" and (isinstance(stop, bool) or not isinstance(stop, (int, float)) or not 0 < stop < 1e7):
        return {"error": "move には新しいSLの価格 stop が必要"}
    known = body.get("currentStop")
    if isinstance(known, bool) or not isinstance(known, (int, float)) or not 0 < known < 1e7:
        return {"error": "currentStop に、直前の show で読んだ「今のSL」を入れる"}
    row = next((r for r in held(db, now) if r["signal_id"] == wanted(body)), None)
    if row is None:
        return {"error": "その番号の保有ポジションはない。show で出る S から始まる番号を signalId に入れる"}
    quote, ticket = (seen or {"symbols": {}})["symbols"].get(row["symbol"]), live(row, seen)
    stop = round(float(stop), quote["digits"] if quote else 5) if kind == "modify" else None
    bad, before = problems(db, row, kind, stop, known, seen, now), row["sl"] or row["stop"]
    price = ticket["close"] if ticket else None
    number = db.execute("INSERT INTO moves(created, signal_id, kind, old, new, price, r, reason, status, error) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (now.isoformat(), row["signal_id"], kind, before, stop, price, round(gain(row, price), 2) if ticket else None,
                         reason.strip(), "refused" if bad else "sent", " / ".join(bad) or None)).lastrowid
    name = f"{row['symbol']} {WORDS[row['action']]} `{row['signal_id']}`"
    if bad:
        return {"status": "refused", "command": None, "text": "\n".join(
            ["## 断りました（記録は残しています）", name, "理由：", *(f"- {b}" for b in bad), "**ポジションはそのままです。**"])}
    cells = [row["magic"], *([f"{stop:.{quote['digits']}f}"] if kind == "modify" else []), int(now.timestamp())]
    return {"status": "sent", "text": name, "move": number, "command": (row["order_id"], kind, cells),
            "done": f"SLを {before} から {stop} に動かしました" if kind == "modify" else "決済しました"}


def wanted(body):
    return str(body.get("signalId") or "").strip().strip("`")


def without(signal, fill, closed, bars):
    """R at the first stop or the target, whichever the candles after the exit touch first (None = not decided yet).
    The candle of the exit counts: until then neither was touched. Friday's clean-up ends it as it would end the real one."""
    bars, size = sorted(bars, key=lambda b: b["open_time"]), abs(fill - signal["stop"])
    if not bars or signals.when(bars[0]["open_time"]) > closed:
        return None
    buy = signal["action"] == "buy"
    r = lambda price: round((price - fill) * (1 if buy else -1) / size, 2)
    for bar in bars:
        at = signals.when(bar["open_time"])
        if at + signals.M5 <= closed:
            continue
        if not bar.get("is_closed"):
            return None
        if at.weekday() >= 5 or at.weekday() == 4 and (at.hour, at.minute) >= (19, 50):
            return r(bar["open"])
        if bar["low"] <= signal["stop"] if buy else bar["high"] >= signal["stop"]:
            return r(signal["stop"])
        if bar["high"] >= signal["target"] if buy else bar["low"] <= signal["target"]:
            return r(signal["target"])
    return None


def compare(db, symbol, chart):
    """Fill in "kept" for the ended trades of this symbol that muse had changed."""
    for row in db.execute("""SELECT s.*, o.fill FROM signals s JOIN orders o ON o.signal_id=s.id WHERE s.symbol=? AND o.state='closed' AND o.kept IS NULL
            AND s.closed IS NOT NULL AND s.id IN (SELECT signal_id FROM moves WHERE status='done')""", (symbol,)).fetchall():
        kept = without(row, row["fill"], datetime.fromisoformat(row["closed"]), chart["bars"]["M5"])
        if kept is not None:
            db.execute("UPDATE orders SET kept=? WHERE signal_id=?", (kept, row["id"]))
