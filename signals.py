"""Signals from the trading agent (muse): checked and written down. orders.py sends them to the demo account when that is
switched on, and then the results come from MT4 instead of the candles.

What would have happened is worked out from the 5-minute candles after the signal, so plans and entries can be reviewed
before any order is placed. When one candle touches both the stop and the target, it counts as the stop.
"""
import json
from datetime import datetime, timedelta, timezone
from secrets import token_hex
from threading import Lock

import orders

ACTIONS, ENTRIES = ("buy", "sell", "skip"), ("market", "limit", "stop")
MIN_RATIO, MAX_OPEN, MAX_LOSSES, MAX_DAY_R, MAX_MINUTES = 1.5, 2, 3, -3.0, 24 * 60
OPEN = ("waiting", "entered")
RESULTS = {"waiting": "入る価格を待っている", "entered": "入った後、決着待ち", "target": "利確に届いた", "stop": "損切りに届いた",
           "expired": "入らないまま期限切れ", "unknown": "足が残っておらず判定できない",
           "closed": "途中で決済した", "trail": "動かしたSLで決済した"}
JST = timezone(timedelta(hours=9))
LOCK = Lock()
NAMES = {"claude": "Claude", "codex": "ChatGPT"}
STANCES = {"buy_only": "買いだけ", "sell_only": "売りだけ", "both": "買いも売りも可", "stand_aside": "様子見"}
PIPS = {"GBPUSD#": 0.0001, "USDJPY#": 0.01, "GOLD#": 0.1}
M5, H1 = timedelta(minutes=5), timedelta(hours=1)


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS signals(id TEXT PRIMARY KEY, created TEXT NOT NULL, symbol TEXT NOT NULL,
        action TEXT NOT NULL, entry_type TEXT, entry REAL, stop REAL, target REAL, expires TEXT, plan_id TEXT, reason TEXT NOT NULL,
        price REAL NOT NULL, status TEXT NOT NULL, problems TEXT NOT NULL, result TEXT, r REAL, closed TEXT)""")


def outcome(signal, bars, seen):
    """(result, R, time) of an accepted signal. bars: M5, any order. seen: the time of the newest price.
    Only closed candles count, so it does not matter when somebody asks. A candle that runs past the expiry cannot fill it."""
    bars = sorted(bars, key=lambda b: b["open_time"])
    start, expires = when(signal["created"]), when(signal["expires"])
    if not bars or when(bars[0]["open_time"]) > start:
        return "unknown", None, None
    buy, entry, stop, target = signal["action"] == "buy", signal["entry"], signal["stop"], signal["target"]
    entered = signal["entry_type"] == "market"
    for bar in bars:
        at = when(bar["open_time"])
        if at < start:  # the candle in which the signal came also holds older prices
            continue
        end, fresh = at + M5, False
        if not entered and end > expires:
            break
        if not bar.get("is_closed"):
            return "entered" if entered else "waiting", None, None
        if not entered:
            up = (signal["entry_type"] == "stop") == buy  # the price has to rise to the entry
            if not (bar["high"] >= entry if up else bar["low"] <= entry):
                continue
            entered = fresh = True
        if bar["low"] <= stop if buy else bar["high"] >= stop:
            return "stop", -1.0, end.isoformat()
        # With a limit entry the target may have been touched before the entry, so it does not count in that candle. A stop
        # entry lies between the old price and the target, so there the entry always came first.
        if (not fresh or signal["entry_type"] == "stop") and (bar["high"] >= target if buy else bar["low"] <= target):
            return "target", round(abs(target - entry) / abs(entry - stop), 2), end.isoformat()
    if entered:
        return "entered", None, None
    return ("expired", None, signal["expires"]) if seen >= expires else ("waiting", None, None)


def settle(db, symbol, chart):
    """Work out every undecided signal of this symbol again. Decided ones never change."""
    for row in db.execute("SELECT * FROM signals WHERE symbol=? AND status='accepted' AND result IN ('waiting','entered') "
                          "AND id NOT IN (SELECT signal_id FROM orders)",
                          (symbol,)).fetchall():
        db.execute("UPDATE signals SET result=?, r=?, closed=? WHERE id=?",
                   (*outcome(row, chart["bars"]["M5"], when(chart["captured_at"])), row["id"]))


def halted(decided, now):
    """Why no more signals are taken today. decided: oldest first. Once reached, a later win does not lift it."""
    day = lambda t: t.astimezone(JST).date()
    total, streak, why = 0.0, 0, set()
    for d in decided:
        today = day(when(d["closed"])) == day(now)
        streak = streak + 1 if d["r"] < 0 else 0
        total += d["r"] if today else 0
        if today and total <= MAX_DAY_R + 1e-9:
            why.add(f"今日の合計が{MAX_DAY_R:g}Rに達したので、日本時間の翌日まで停止")
        if today and streak >= MAX_LOSSES:
            why.add(f"{MAX_LOSSES}連敗したので、日本時間の翌日まで停止")
    return sorted(why)


def numbers(body):
    values = [body.get(k) for k in ("entry", "stop", "target")]
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1e7 for v in values):
        return None
    return [float(v) for v in values]


def can_fill(signal):
    """Whether one whole M5 candle fits between the signal and its expiry. Nothing shorter can be judged."""
    start, size = when(signal["created"]).timestamp(), M5.total_seconds()
    return -(-start // size) * size + size <= when(signal["expires"]).timestamp()


def invalidated(plan, chart, price):
    """Whether the plan's own end has come: by the price now, or by an H1 candle closed since the plan was made."""
    limit, above = plan["plan"]["invalidation"]["price"], plan["plan"]["invalidation"]["when"] == "above"
    closes = [b["close"] for b in chart["bars"]["H1"] if b.get("is_closed") and when(b["open_time"]) + H1 > when(plan["created"])]
    return any(c > limit if above else c < limit for c in [price, *closes])


def check(signal, plan, chart, price, undecided, decided, now):
    """The reasons this signal is refused (empty = accepted)."""
    bad, buy = [], signal["action"] == "buy"
    entry, stop, target = signal["entry"], signal["stop"], signal["target"]
    if not (stop < entry < target if buy else target < entry < stop):
        return ["損切り・入る価格・利確の並びが逆"]
    if abs(target - entry) < MIN_RATIO * abs(entry - stop) - 1e-9:
        bad.append(f"利確が損切りの{MIN_RATIO}倍に届かない")
    if signal["entry_type"] != "market":
        below = (signal["entry_type"] == "limit") == buy  # where a pending order has to be
        if not (entry < price if below else entry > price):
            bad.append("指値・逆指値の価格が、今の価格に対して逆の側にある")
        if not can_fill(signal):
            bad.append("期限までに5分足が1本も収まらない。有効な時間を15分以上にする（方針の期限が近い時は新しい方針を待つ）")
    if plan is None:
        bad.append("使った方針が見つからないか、期限切れか、新しい方針に置き換わっている")
    else:
        p = plan["plan"]
        if not any(z["side"] == signal["action"] and z["low"] - 1e-9 <= entry <= z["high"] + 1e-9 for z in p["zones"]):
            bad.append("入る価格が、方針の同じ向きの価格帯に入っていない")
        if invalidated(plan, chart, price):
            bad.append("方針のやめる条件が成立している")
    if any(u["symbol"] == signal["symbol"] for u in undecided):
        bad.append("この銘柄には、まだ決着していないシグナルがある")
    if len(undecided) >= MAX_OPEN:
        bad.append(f"決着していないシグナルが全体で{MAX_OPEN}つある")
    bad += halted(decided, now)
    return bad


def receive(db, body, charts, price, plans, now, seen=False):
    """Write one signal down. Returns what the agent is told. charts: the signal's own chart first, then those of the other
    symbols with undecided signals (None when its prices could not be read). seen: the report of MT4; False = orders are off."""
    chart = next(iter(charts.values()))
    action, kind, minutes, reason = (body.get(k) for k in ("action", "entryType", "expiresMinutes", "reason"))
    if action not in ACTIONS or not isinstance(reason, str) or not 5 <= len(reason.strip()) <= 2000:
        return {"error": "action は buy / sell / skip、reason は5〜2000字で必要"}
    signal = {"id": f"S{now:%Y%m%dT%H%M%S}-{chart['symbol'].strip('#')}-{token_hex(3)}", "created": now.isoformat(), "symbol": chart["symbol"],
              "action": action, "entry_type": None, "entry": None, "stop": None, "target": None, "expires": None,
              "plan_id": str(body.get("planId") or "")[:80], "reason": reason.strip(), "price": price, "status": "skipped",
              "problems": [], "result": None, "r": None, "closed": None}
    for symbol, other in charts.items():  # the limits below look at every symbol
        if other:
            settle(db, symbol, other)
    if action != "skip":
        values = numbers({**body, "entry": price} if kind == "market" else body)
        if kind not in ENTRIES or values is None or isinstance(minutes, bool) or not isinstance(minutes, (int, float)) \
                or not 5 <= minutes <= MAX_MINUTES:
            return {"error": f"entryType は market / limit / stop、価格3つと expiresMinutes（5〜{MAX_MINUTES}）が必要"}
        plan = next((p for p in plans if p["id"] == signal["plan_id"]), None)
        expires = now + timedelta(minutes=minutes)
        if plan:
            expires = min(expires, when(plan["expires"]))
        signal.update(entry_type=kind, entry=values[0], stop=values[1], target=values[2], expires=expires.isoformat())
        undecided = db.execute("SELECT * FROM signals WHERE result IN ('waiting','entered')").fetchall()
        decided = [dict(d) for d in db.execute("SELECT * FROM signals WHERE r IS NOT NULL ORDER BY closed, created").fetchall()]
        signal["problems"] = check(signal, plan, chart, price, undecided, decided, now)
        unread = [symbol for symbol, other in charts.items() if other is None]
        if unread:
            signal["problems"].append("決着を確認できない銘柄があり、全体の制限を判断できない：" + " / ".join(unread))
        if seen is not False:
            signal["problems"] += orders.problems(signal, seen, now)
        signal["status"] = "rejected" if signal["problems"] else "accepted"
        if signal["status"] == "accepted":
            signal["result"] = "entered" if kind == "market" else "waiting"
    db.execute(f"INSERT INTO signals({','.join(signal)}) VALUES({','.join('?' * len(signal))})",
               [json.dumps(v, ensure_ascii=False) if k == "problems" else v for k, v in signal.items()])
    head = {"accepted": "受け付けて記録しました", "rejected": "断りました（記録は残しています）", "skipped": "見送りを記録しました"}[signal["status"]]
    out = [f"## {head}", f"番号 `{signal['id']}`　{signal['symbol']}　今の価格 {price}"]
    if signal["problems"]:
        out += ["理由："] + [f"- {p}" for p in signal["problems"]]
    if signal["status"] == "accepted":
        out.append(f"有効期限 {when(signal['expires']).astimezone(JST):%m/%d %H:%M}（日本時間）")
    command = None
    if signal["status"] == "accepted" and seen is not False:
        command = orders.prepare(db, signal, plan["trader"], seen, now)
    else:
        out.append("**注文は出していません。**" if seen is not False else "**実際の注文は出していません。今は検査と記録だけです。**")
    return {"status": signal["status"], "id": signal["id"], "text": "\n".join(out), "command": command}


def glance(db, chart, price, plans, now):
    """A few lines that tell whether it is worth reading everything. How near is near enough is said in Dify's knowledge, not here."""
    symbol, pip = chart["symbol"], PIPS[chart["symbol"]]
    recent = [b for b in chart["bars"]["M5"] if when(b["open_time"]) + M5 > now - timedelta(minutes=30)]
    low, high = min([price, *(b["low"] for b in recent)]), max([price, *(b["high"] for b in recent)])
    out, near = [f"## {symbol} の価格チェック", f"今の価格 {price}（{when(chart['captured_at']).astimezone(JST):%m/%d %H:%M} 日本時間）。"
                 f"直近30分の範囲 {low}〜{high}"], []
    if len(plans) == 2:
        views = [STANCES[p["plan"]["stance"]] for p in plans]
        out.append(f"2人の構え：同じ（{views[0]}）" if views[0] == views[1] else
                   "2人の構え：違う（" + "、".join(f"{NAMES[p['trader']]}は{v}" for p, v in zip(plans, views)) + "）")
    for plan in plans:
        name, ended = NAMES[plan["trader"]], invalidated(plan, chart, price)
        out.append(f"### {name} の方針 `{plan['id']}`（{when(plan['expires']).astimezone(JST):%m/%d %H:%M} まで）")
        if ended:
            out.append("- **やめる条件が成立している。この方針では売買しない。**")
        for z in plan["plan"]["zones"]:
            away = max(z["low"] - price, price - z["high"], 0) / pip
            if not ended:
                near.append(round(away, 1))
            out.append(f"- {'買い' if z['side'] == 'buy' else '売り'} {z['low']}〜{z['high']}："
                       + ("**今、価格帯の中**" if away <= 1e-6 else f"あと {away:.1f} pips")
                       + ("（直近30分に価格帯へ入った）" if away > 1e-6 and low <= z["high"] and high >= z["low"] else ""))
        if not plan["plan"]["zones"]:
            out.append("- 価格帯なし（様子見の方針）")
    if not plans:
        out.append("有効な方針は今ありません。売買しないこと。")
    mine = db.execute("SELECT * FROM signals WHERE symbol=? AND result IN ('waiting','entered')", (symbol,)).fetchall()
    out += [f"決着していないシグナル：{'買い' if r['action'] == 'buy' else '売り'} {r['entry']}（{RESULTS[r['result']]}）" for r in mine] \
        or ["決着していないシグナル：なし"]
    decided = [dict(d) for d in db.execute("SELECT * FROM signals WHERE r IS NOT NULL ORDER BY closed, created").fetchall()]
    out += [f"**停止中：{why}**" for why in halted(decided, now)]
    out.append(f"使える価格帯までの最短：{min(near):.1f} pips" if near else "使える価格帯：なし")
    return {"text": "\n".join(out), "nearest": min(near) if near else None, "open": len(mine)}


def feedback(db, symbol):
    """The signals and what would have become of them, newest first, with the plan's own review point."""
    rows = db.execute("SELECT * FROM signals WHERE symbol=? ORDER BY created DESC", (symbol,)).fetchall()
    done = [r for r in rows if r["r"] is not None]
    count = lambda status: sum(r["status"] == status for r in rows)
    out = [f"## {symbol} の記録と結果（デモ口座。「デモ注文」と付かないものは計算上の結果）",
           f"受付 {count('accepted')}件／断り {count('rejected')}件／見送り {count('skipped')}件。決着 {len(done)}件、"
           f"勝ち {sum(r['r'] > 0 for r in done)}件、合計 {sum(r['r'] for r in done):+.2f}R"]
    if not rows:
        out.append("まだシグナルの記録はありません。")
    for r in rows[:20]:
        at = f"{when(r['created']).astimezone(JST):%m/%d %H:%M}"
        if r["status"] == "skipped":
            out.append(f"- {at} 見送り（{r['price']}）：{r['reason']}")
            continue
        line = (f"- {at} {'買い' if r['action'] == 'buy' else '売り'} {r['entry']}（損切り {r['stop']}／利確 {r['target']}）→ "
                + (RESULTS[r["result"]] + (f"（{r['r']:+.2f}R）" if r["r"] is not None else "") if r["status"] == "accepted"
                   else "断り：" + " / ".join(json.loads(r["problems"]))))
        order = db.execute("SELECT * FROM orders WHERE signal_id=? AND ticket IS NOT NULL", (r["id"],)).fetchone()
        if order:
            line += (f"　デモ注文 #{order['ticket']}" + (f" {order['lots']}ロット" if order["lots"] else "")
                     + (f" 損益 {order['money']:+,.0f}" if order["money"] is not None else ""))
        out += [line, f"  - 理由：{r['reason']}", *(orders.story(db, r["id"]) if order else [])]
        plan = db.execute("SELECT plan FROM plans WHERE id=?", (r["plan_id"],)).fetchone()
        if plan:
            out.append(f"  - 方針 `{r['plan_id']}` の振り返りで見る点：{json.loads(plan['plan'])['reviewPoint']}")
    return {"text": "\n".join(out), "count": len(rows), "decided": len(done)}
