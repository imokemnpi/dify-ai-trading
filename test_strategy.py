"""python test_strategy.py (inside the image): no AI and no market is called."""
import copy, os, sys, tempfile, time
from threading import Thread
from datetime import datetime, timedelta, timezone
os.environ["FX_STRATEGY_DB"] = tempfile.mkdtemp() + "/p.sqlite3"
sys.path.insert(0, "/app")
import strategy as s
passed = 0
def ok(name, value):
    global passed
    assert value, name
    passed += 1
NOW = datetime(2026, 12, 16, 8, tzinfo=timezone.utc)
bar = dict(open=1.28, high=1.281, low=1.279, close=1.28, sma21=1.29, sma75=None, is_closed=True, open_time="2026-12-16T07:00:00Z")
CHART = {"symbol": "GBPUSD#", "freshness": "ready", "captured_at": "2026-12-16T07:59:00Z", "bars": {f: [dict(bar)] * 80 for f in s.BARS},
         "main_pc_drawings": {"captured_at": "2026-12-14T08:00:00+00:00", "objects": [
             {"kind": "horizontal_line", "color": 128, "anchors": [{"price": 1.3}]}, {"kind": "arrow", "anchors": []}]}}
PLAN = {"directions": dict.fromkeys(("W1", "D1", "H4", "H1"), "down"), "stance": "sell_only", "scenario": "戻り売り",
        "zones": [{"side": "sell", "low": 1.284, "high": 1.286, "stop": 1.288, "target": 1.276, "trigger": "t", "reason": "r"}],
        "invalidation": {"price": 1.29, "when": "above", "reason": "r"}, "validHours": 12, "cautions": "c", "reviewPoint": "v"}
def changed(**kw):
    p = copy.deepcopy(PLAN); zone = kw.pop("zone", None); p.update(kw)
    if zone: p["zones"][0].update(zone)
    return p
ok("good plan", s.check(PLAN, 1.28) == [])
ok("stop on the wrong side", s.check(changed(zone={"stop": 1.28}), 1.28))
ok("buy zone in a sell plan", s.check(changed(zone={"side": "buy", "stop": 1.28, "target": 1.30}), 1.28))
ok("small target", s.check(changed(zone={"target": 1.282}), 1.28))
ok("far price", s.check(changed(zone={"target": 1.1}), 1.28))
ok("already invalid", s.check(changed(invalidation={"price": 1.27, "when": "above", "reason": ""}), 1.28))
ok("too long", s.check(changed(validHours=48), 1.28))
ok("stand aside with zone", s.check(changed(stance="stand_aside"), 1.28))
ok("stand aside", s.check(changed(stance="stand_aside", zones=[]), 1.28) == [])
ok("no zone", s.check(changed(zones=[]), 1.28))
ok("buy plan", s.check(changed(stance="buy_only", zone={"side": "buy", "low": 1.276, "high": 1.277, "stop": 1.275, "target": 1.282}), 1.28) == [])
ok("zone beyond the invalidation", s.check(changed(invalidation={"price": 1.282, "when": "above", "reason": ""}), 1.28))
ok("zone partly beyond it is fine", s.check(changed(invalidation={"price": 1.285, "when": "above", "reason": ""}), 1.28) == [])
ok("buy zone beyond the invalidation", s.check(changed(stance="buy_only", zone={"side": "buy", "low": 1.274, "high": 1.275, "stop": 1.273, "target": 1.282},
   invalidation={"price": 1.277, "when": "below", "reason": ""}), 1.28))
ok("no tool used", s.used_tools('{"type":"turn.started"}\n{"type":"item.completed","item":{"type":"agent_message","text":"x"}}\nnoise') == [])
ok("tool use is seen", s.used_tools('{"type":"item.started","item":{"type":"command_execution"}}') == ["command_execution"])
text = s.market_text(CHART, NOW)
ok("line age and frame", "約48時間前" in text and "D1 水平線 1.3" in text)
ok("arrows left out", text.count("\n- ") == 1)
seen = []
body = {"symbol": "GBPUSD#", "trader": "claude", "instructions": "指示" * 300}
run = lambda plan, at=NOW, b=body: s.make(b, ask=lambda t, p, d: (seen.append(p), plan)[1], market=lambda x, d: CHART, now=at)
row = run(PLAN)
ok("instructions come from the request", seen[0].startswith("指示指示") and "### H4" in seen[0])
ok("readable", "売りだけ" in row["text"] and "1.284〜1.286" in row["text"] and "48時間前" in row["text"])
ok("latest", len(s.latest("GBPUSD#", NOW + timedelta(hours=1))["plans"]) == 1)
ok("expired plans are not served", s.latest("GBPUSD#", NOW + timedelta(hours=13))["plans"] == [])
run(changed(validHours=1), NOW + timedelta(minutes=1))
ok("an older plan does not come back", s.latest("GBPUSD#", NOW + timedelta(hours=2))["plans"] == [])
with s.database() as db: db.execute("delete from plans where id!=?", (row["id"],))
def refused(code, f):
    try: f()
    except s.PlanError as e: return e.code == code
ok("bad plan refused", refused("plan_rejected", lambda: run(changed(validHours=48), NOW + timedelta(minutes=5))))
ok("the bad one is kept but not served", s.latest("GBPUSD#", NOW + timedelta(hours=1))["plans"][0]["id"] == row["id"]
   and s.database().execute("select count(*) from plans where status='rejected'").fetchone()[0] == 1)
ok("other symbol", refused("invalid_request", lambda: run(PLAN, b={**body, "symbol": "EURUSD"})))
ok("empty instructions", refused("invalid_request", lambda: run(PLAN, b={**body, "instructions": ""})))
ok("lock released after errors", not s.LOCKS["claude"].locked())
ok("exactly 1.5 is accepted", s.check(changed(stance="buy_only", zone={"side": "buy", "low": 1.279, "high": 1.280, "stop": 1.278, "target": 1.283},
   invalidation={"price": 1.27, "when": "below", "reason": ""}), 1.28) == [])
for when in ("above", "below"):
    ok("price on the limit has not crossed it: " + when, s.check(changed(invalidation={"price": 1.28, "when": when, "reason": ""},
       zone={"low": 1.277, "high": 1.279, "stop": 1.281, "target": 1.27} if when == "above" else None), 1.28) == [])
ok("below is checked too", s.check(changed(invalidation={"price": 1.29, "when": "below", "reason": ""}), 1.28))
calls, fresh = [], ["ready"]
def fetch(path, post=False, seconds=30):
    calls.append(path); time.sleep(0.2)
    return {"marketContext": {"charts": [{**CHART, "freshness": fresh[0]}]}}
s.fetch = fetch
soon = lambda: time.monotonic() + 20
two = [Thread(target=s.market, args=("GBPUSD#", soon())) for _ in range(2)]
[t.start() for t in two]; [t.join() for t in two]
ok("one collection for both AIs", calls == ["/collect", "/analysis-context"])
ok("no time left", refused("timed_out", lambda: s.market("GBPUSD#", time.monotonic())))
s.COLLECT_LOCK.acquire()
ok("waiting for the other AI has a limit", refused("timed_out", lambda: s.market("GBPUSD#", time.monotonic() + 1.2)))
s.COLLECT_LOCK.release()
s.SNAPSHOT["at"], fresh[0] = None, "stale"
ok("old data refused", refused("market_data_stale", lambda: s.market("GBPUSD#", soon())))
import inspect
def paused(minutes, freshness="stale"):
    seen = (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
    s.SNAPSHOT.update(at=time.monotonic(), charts=[{**CHART, "symbol": "GBPUSD#", "freshness": freshness, "captured_at": seen}])
paused(20); ok("a plan can use data from before a short pause", s.plan_market("GBPUSD#", soon())["symbol"] == "GBPUSD#")
ok("a trade cannot", refused("market_data_stale", lambda: s.market("GBPUSD#", soon())))
paused(80); ok("too old for a plan too", refused("market_data_stale", lambda: s.plan_market("GBPUSD#", soon())))
paused(2, "disconnected"); ok("other faults still stop a plan", refused("market_data_stale", lambda: s.plan_market("GBPUSD#", soon())))
ok("only the plans use it", inspect.signature(s.make).parameters["market"].default is s.plan_market and inspect.signature(s.take_signal).parameters["market"].default is s.market)
s.SNAPSHOT.update(at=None, charts=None)

# --- signals: record only ---
import signals as g
s.database().execute("select 1")
with s.database() as db: db.execute("delete from plans")
T = datetime(2026, 12, 16, 9, tzinfo=timezone.utc)
def bars5(*moves, start=T - timedelta(minutes=10)):
    return [dict(open_time=(start + timedelta(minutes=5 * i)).isoformat().replace("+00:00", "Z"), open=1.28, close=1.28, high=h, low=l, is_closed=True)
            for i, (h, l) in enumerate(moves)]
def chart5(*moves, seen=None, close=1.28, h1=None):
    bars = bars5(*moves)
    return {**CHART, "captured_at": (seen or T).isoformat(), "bars": {**CHART["bars"], "M15": [{**bar, "close": close}], "M5": bars[::-1], "H1": h1 or [bar]}}
FLAT = (1.2805, 1.2795)
plan = run(PLAN, T - timedelta(minutes=1))  # sell 1.284-1.286, stops above 1.29
GOOD = {"symbol": "GBPUSD#", "action": "sell", "entryType": "limit", "entry": 1.285, "stop": 1.287, "target": 1.281, "expiresMinutes": 60,
        "planId": plan["id"], "reason": "戻り売りの形を確認"}
send = lambda at=T, chart=None, **kw: s.take_signal({**GOOD, **kw}, market=lambda x, d: chart or chart5(FLAT, FLAT), now=at)
def clean():
    with s.database() as db: db.execute("delete from signals")
def put(r, closed, symbol="GBPUSD#", result="stop"):
    with s.database() as db:
        db.execute("insert into signals values(?,?,?,'sell','limit',1,1,1,?,'','x',1,'accepted','[]',?,?,?)",
                   (f"x{db.execute('select count(*) from signals').fetchone()[0]}", closed, symbol, closed, result, r, closed))
got = send()
ok("accepted, and says no order was sent", got["status"] == "accepted" and "実際の注文は出していません" in got["text"])
ok("one per symbol", "まだ決着していない" in send(T + timedelta(seconds=1))["text"])
clean()
for name, kw, word in (("zone", {"entry": 1.283}, "価格帯"), ("order", {"stop": 1.28}, "並び"), ("ratio", {"target": 1.2845}, "1.5倍"),
                       ("plan", {"planId": "P1"}, "方針が見つからない"), ("side", {"action": "buy", "stop": 1.283, "target": 1.289}, "価格帯"),
                       ("wrong side of the price", {"entryType": "stop"}, "逆の側"), ("market outside the zone", {"entryType": "market", "target": 1.265}, "価格帯")):
    got = send(**kw); ok("refused: " + name, got["status"] == "rejected" and word in got["text"])
ok("invalidated by price", "やめる条件" in send(chart=chart5(FLAT, FLAT, close=1.291))["text"])
ok("invalidated by a closed H1 candle", "やめる条件" in send(chart=chart5(FLAT, FLAT, h1=[{**bar, "close": 1.291, "open_time": T.isoformat()}]))["text"])
ok("an H1 close from before the plan does not count", send(chart=chart5(FLAT, FLAT, h1=[{**bar, "close": 1.291}]))["status"] == "accepted")
clean()
for name, kw in (("action", {"action": "hold"}), ("text price", {"entry": "1.285"}), ("nan", {"stop": float("nan")}), ("minutes", {"expiresMinutes": 1}), ("reason", {"reason": ""})):
    ok("bad request: " + name, refused("invalid_request", lambda: send(**kw)))
ok("skip needs no prices", send(action="skip", entry=None, stop=None, target=None, entryType=None, expiresMinutes=None)["status"] == "skipped")
ok("bad requests leave nothing", s.database().execute("select count(*) from signals").fetchone()[0] == 1)
def other(symbol, action="sell", entry=1.285, stop=1.287, target=1.281, at=T - timedelta(minutes=10)):
    with s.database() as db:
        db.execute("insert into signals values(?,?,?,?,'limit',?,?,?,?,'','x',1,'accepted','[]','waiting',null,null)",
                   (symbol, at.isoformat(), symbol, action, entry, stop, target, (T + timedelta(hours=5)).isoformat()))
clean(); other("GOLD#"); other("USDJPY#")
ok("two in all", "全体で2つ" in send()["text"])
clean(); other("GOLD#"); other("USDJPY#")
hits = lambda x, d: chart5(FLAT, FLAT) if x == "GBPUSD#" else chart5((1.2852, 1.284), (1.2871, 1.284))
ok("other symbols are settled first", s.take_signal(GOOD, market=hits, now=T)["status"] == "accepted"
   and s.database().execute("select count(*) from signals where result='stop'").fetchone()[0] == 2)
clean(); other("GOLD#"); [put(-1.0, (T - timedelta(hours=k)).isoformat()) for k in (1, 2)]
ok("losses never stop the day", s.take_signal(GOOD, market=hits, now=T)["status"] == "accepted")
def no_gold(x, d):
    if x == "GOLD#": raise s.PlanError(503, "market_data_stale")
    return chart5(FLAT, FLAT)
clean(); other("GOLD#")
got = s.take_signal(GOOD, market=no_gold, now=T)
ok("another symbol cannot be read", got["status"] == "rejected" and "GOLD#" in got["text"])
clean(); [put(-1.0, (T - timedelta(hours=k)).isoformat()) for k in (1, 2, 3)]
got = send(); ok("three losses and -3R do not stop it", got["status"] == "accepted" and "停止" not in got["text"])
clean(); [put(-1.0, (T - timedelta(hours=k)).isoformat()) for k in (20, 21, 22)]
ok("the next day it goes on", send()["status"] == "accepted")
clean(); [put(-1.0, (T - timedelta(hours=k)).isoformat()) for k in (2, 3, 4)]; put(2.0, (T - timedelta(hours=1)).isoformat(), result="target")
ok("losses then a win: still open", send()["status"] == "accepted")
ok("the H1 candle in which the plan was made counts once closed", "やめる条件" in send(chart=chart5(FLAT, FLAT,
   h1=[{**bar, "close": 1.291, "open_time": (T - timedelta(hours=1)).isoformat()}]))["text"])
sig = {"created": T.isoformat(), "expires": (T + timedelta(minutes=60)).isoformat(), "action": "sell", "entry_type": "limit", "entry": 1.285, "stop": 1.287, "target": 1.281}
result = lambda *m, seen=T, **kw: g.outcome({**sig, **kw}, bars5(FLAT, FLAT, *m), seen)
HIT = (1.2852, 1.284)
ok("waiting", result(FLAT)[0] == "waiting")
ok("entered", result(HIT)[0] == "entered")
ok("target", result(HIT, (1.284, 1.2809))[:2] == ("target", 2.0))
ok("stop", result(HIT, (1.2871, 1.285))[:2] == ("stop", -1.0))
ok("both in one candle is the stop", result(HIT, (1.2871, 1.2809))[0] == "stop")
ok("target in the candle of the entry does not count", result((1.2852, 1.2809))[0] == "entered")
STOPIN = dict(action="buy", entry_type="stop", entry=1.286, stop=1.284, target=1.29)
ok("a stop entry can reach its target in the same candle", result((1.2901, 1.285), **STOPIN)[0] == "target")
ok("but the stop still comes first", result((1.2901, 1.2839), **STOPIN)[0] == "stop")
for minute, minutes, fits in ((1, 5, False), (1, 9, True), (0, 5, True), (1, 8, False)):
    at = T + timedelta(minutes=minute)
    ok(f"one whole candle: {minute}+{minutes}", g.can_fill({"created": at.isoformat(), "expires": (at + timedelta(minutes=minutes)).isoformat()}) == fits)
ok("expired", result(*[FLAT] * 12, HIT, seen=T + timedelta(minutes=64))[0] == "expired" and result(FLAT, seen=T + timedelta(hours=2))[0] == "expired")
forming = bars5(FLAT, FLAT, HIT, (1.284, 1.2809)); forming[-1]["is_closed"] = False
ok("a target in an open candle is not final", g.outcome(sig, forming, T)[0] == "entered")
ok("a candle running past the expiry cannot fill", result(HIT, expires=(T + timedelta(minutes=2)).isoformat(), seen=T + timedelta(minutes=6))[0] == "expired")
last = bars5(FLAT, FLAT, HIT); last[-1]["is_closed"] = False
ok("the last candle before the expiry is waited for", g.outcome({**sig, "expires": (T + timedelta(minutes=5)).isoformat()}, last, T + timedelta(minutes=5))[0] == "waiting")
ok("older candles do not count", g.outcome(sig, bars5(HIT, HIT, FLAT), T)[0] == "waiting")
ok("candles gone", g.outcome(sig, bars5(FLAT, start=T + timedelta(minutes=5)), T)[0] == "unknown")
buy = dict(action="buy", entry=1.275, stop=1.273, target=1.279)
ok("buy limit", result((1.276, 1.2749), (1.2791, 1.276), **buy)[0] == "target")
ok("buy stop order", result((1.2861, 1.285), (1.291, 1.286), action="buy", entry_type="stop", entry=1.286, stop=1.284, target=1.29)[0] == "target")
ok("market order is in at once", result((1.284, 1.2809), entry_type="market")[0] == "target")
clean(); send()
later = lambda x, d: chart5(FLAT, FLAT, HIT, (1.284, 1.2809))
got = s.show_feedback("GBPUSD#", market=later)
ok("feedback shows the result", got["decided"] == 1 and "+2.00R" in got["text"] and "振り返りで見る点" in got["text"])
def closed_market(x, d): raise s.PlanError(503, "market_data_stale")
ok("a decided result stays", s.show_feedback("GBPUSD#", market=closed_market)["decided"] == 1)
send(T + timedelta(minutes=20))
ok("feedback without new prices", "更新できなかった" in s.show_feedback("GBPUSD#", market=closed_market)["text"])
def no_m5(x, d):
    c = chart5(FLAT); return {**c, "bars": {**c["bars"], "M5": []}}
clean()
ok("a too short pending signal is refused", "5分足が1本も" in send(T + timedelta(minutes=1), expiresMinutes=5)["text"])
ok("a market order may be short", "5分足が1本も" not in send(T + timedelta(minutes=1), entryType="market", target=1.265, expiresMinutes=5)["text"])
clean(); send()
ok("no M5: nothing is decided", "更新できなかった" in s.show_feedback("GBPUSD#", market=no_m5)["text"]
   and s.database().execute("select result from signals").fetchone()[0] == "waiting")
ok("no M5: no new signal", refused("bars_missing", lambda: send(chart=no_m5(0, 0))) and refused("bars_missing", lambda: s.show_market("GBPUSD#", market=no_m5)))
shown = s.show_market("GBPUSD#", market=lambda x, d: CHART | {"bars": {**CHART["bars"], "M5": CHART["bars"]["H1"]}}, now=NOW)
ok("market data has M5", "### M5" in shown["text"] and shown["price"] == 1.28)
ok("unknown symbol", refused("invalid_request", lambda: s.show_market("EURUSD")) and refused("invalid_request", lambda: s.show_feedback("")))
clean()
look = lambda *moves, at=T, **kw: s.show_check("GBPUSD#", market=lambda x, d: chart5(*moves, **kw), now=at)
got = look(FLAT, FLAT)
ok("far from the zone", got["nearest"] == 40 and got["open"] == 0 and "あと 40.0 pips" in got["text"] and "シグナル：なし" in got["text"])
ok("it was in the zone a moment ago", "直近30分に価格帯へ入った" in look((1.2841, 1.28), FLAT)["text"])
ok("the plan's end", "やめる条件が成立" in (got := look(FLAT, h1=[{**bar, "close": 1.291, "open_time": (T - timedelta(hours=1)).isoformat()}]))["text"] and got["nearest"] is None)
ok("no plan left", "有効な方針は今ありません" in look(FLAT, at=T + timedelta(days=3))["text"])
send(); ok("my own open signal", look(FLAT, FLAT)["open"] == 1)
clean(); [put(-1.0, (T - timedelta(hours=k)).isoformat()) for k in (1, 2, 3)]
ok("no stop is said after losses", "停止" not in look(FLAT)["text"])
clean()
import messages as m
from contextlib import closing
def said(work):
    with closing(s.database()) as db, db: return work(db)
ok("no message yet", s.show_notes(NOW)["count"] == 0)
first = said(lambda db: m.say(db, " 今日は見るだけ ", 1, NOW)); said(lambda db: m.say(db, "二つ目", 7, NOW))
ok("messages are shown in order", s.show_notes(NOW)["text"].index("今日は見るだけ") < s.show_notes(NOW)["text"].index("二つ目"))
ok("a message ends", s.show_notes(NOW + timedelta(days=1))["count"] == 1)
def no(work):
    try: work()
    except ValueError: return True
ok("bad messages", no(lambda: said(lambda db: m.say(db, " ", 1, NOW))) and no(lambda: said(lambda db: m.say(db, "x", 91, NOW))) and no(lambda: said(lambda db: m.say(db, "x" * 2001, 1, NOW))))
ok("a reply", "受け取りました" in s.take_reply({"kind": "report", "text": "異常なし"}, NOW)["text"] and "異常なし" in said(lambda db: m.replies(db, 5)))
ok("bad replies", all(refused("invalid_request", lambda b=b: s.take_reply(b, NOW)) for b in ({"kind": "order", "text": "x"}, {"kind": "idea"}, {"kind": "idea", "text": 5}, {"kind": "idea", "text": "x" * 2001})))
for _ in range(m.MAX_REPLIES - 1): s.take_reply({"kind": "idea", "text": "x"}, NOW)
ok("replies have a daily limit", refused("invalid_request", lambda: s.take_reply({"kind": "idea", "text": "x"}, NOW)) and s.take_reply({"kind": "idea", "text": "x"}, NOW + timedelta(days=1))["id"])
ok("no way to write a message over HTTP", set(s.POSTS) == {"/plan", "/signals", "/positions", "/replies", "/page", "/page/public", "/daily", "/directions", "/moves", "/review", "/review/summary", "/meeting/propose", "/meeting/vote", "/meeting/close"})

# ---- demo orders, with a pretended EA: the same files, no MT4
import orders as o
from pathlib import Path
o.FOLDER = Path(tempfile.mkdtemp())
(o.FOLDER / "commands").mkdir(); (o.FOLDER / "receipts").mkdir()
def ea(at, *lines, mode="demo", ready="1", bid=1.28, ask=1.2801, version="1.004"):
    stamp = int(at.timestamp())
    (o.FOLDER / "report.tsv").write_text("\n".join([f"account\t{mode}\tJPY\t1000000.00\t1000000.00\t{stamp}\t7200\t{version}\t{ready}\t1",
        f"symbol\tGBPUSD#\t{bid}\t{ask}\t0.00001\t5\t0\t160\t0.00001\t0.01\t0.01", *lines]) + "\n")
def line(comment, kind, live=True, magic=2601, ticket=77, opened=1.285, closed=None, close=0, money=0, sl=1.287):
    return "\t".join(map(str, ["order", "live" if live else "hist", ticket, magic, comment, kind, "GBPUSD#", 0.5, opened, sl, 1.281, 1, int(closed.timestamp()) if closed else 0, close, money, 0, 0]))
sentto = lambda: [f.read_text().strip().split("\t") for f in sorted((o.FOLDER / "commands").glob("*.txt"))]
def answer(text):
    for f in (o.FOLDER / "commands").glob("*.txt"):
        (o.FOLDER / "receipts" / f.name).write_text(text + "\n"); f.unlink()
def answering(text, **kw):
    def run():
        for _ in range(60):
            if sentto(): return answer(text)
            time.sleep(0.05)
    t = Thread(target=run); t.start(); got = send(wait_=5, **kw); t.join(); return got
def send(at=T, chart=None, wait_=0, **kw): return s.take_signal({**GOOD, **kw}, market=lambda x, d: chart or chart5(FLAT, FLAT), now=at, wait=wait_)
def clean():
    with s.database() as db: db.execute("delete from signals"); db.execute("delete from orders"); db.execute("delete from moves")
    for f in [*(o.FOLDER / "commands").iterdir(), *(o.FOLDER / "receipts").iterdir()]: f.unlink()
def state():
    return dict(s.database().execute("select o.*, s.status, s.result, s.r, s.problems from orders o join signals s on s.id=o.signal_id").fetchone())
def sync(at):
    with s.database() as db: o.sync(db, at)
clean(); ea(T)
ok("off at first: nothing is sent", send()["status"] == "accepted" and not sentto())
with s.database() as db: o.switch(db, "on")
clean(); got = answering("ok\t77")
ok("an order goes out", got["status"] == "accepted" and "#77" in got["text"] and state()["state"] == "placed")
clean(); send(); c = sentto()[0]
ok("the command is what the EA reads", len(c) == 12 and c[0] == "place" and c[2:11] == ["2601", "GBPUSD#", "sell", "1.285", "1.287", "1.281", "5000.0", "limit", str(int((T + timedelta(minutes=60)).timestamp()))] and len(c[1]) <= 24)
ok("no answer yet is said", "まだ返事" in (clean(), send())[1]["text"])
ok("and it blocks a second one", "まだ決着していない" in send(T + timedelta(seconds=1))["text"] and len(sentto()) == 1)
later = T + timedelta(minutes=13); ea(later); sync(later)
ok("no answer at all is a refusal", state()["state"] == "failed" and state()["status"] == "rejected" and state()["result"] is None)
clean(); ea(T); got = answering("error\tprice_passed\t")
ok("MT4 refuses", got["status"] == "rejected" and "通り過ぎた" in got["text"] and state()["status"] == "rejected")
for name, kw, word in (("real account", {"mode": "real"}, "デモ口座ではない"), ("trading off", {"ready": "0"}, "自動売買がオフ"), ("price moved", {"bid": 1.2855, "ask": 1.2856}, "逆か近すぎる")):
    clean(); ea(T, **kw); got = send(); ok("not sent: " + name, got["status"] == "rejected" and word in got["text"] and not sentto())
clean(); ea(T - timedelta(minutes=5)); ok("not sent: old report", "報告が来ていない" in send()["text"] and not sentto())
ea(T); ok("no market orders", "成行を使えない" in (clean(), send(entryType="market", target=1.265))[1]["text"] and not sentto())
ok("too short", "15分より短い" in (clean(), send(expiresMinutes=10))[1]["text"] and not sentto())
ok("weekend", o.weekend(datetime(2026, 12, 18, 19, 40, tzinfo=timezone.utc)) and not o.weekend(datetime(2026, 12, 18, 19, 0, tzinfo=timezone.utc)) and not o.weekend(datetime(2026, 12, 20, 22, 30, tzinfo=timezone.utc)))
def go(*lines, at=T + timedelta(minutes=5), receipt=True):
    clean(); ea(T); send(); name = state()["order_id"]
    if receipt: answer("ok\t77")
    else: [f.unlink() for f in (o.FOLDER / "commands").glob("*.txt")]
    ea(at, *[line(**{"comment": name, **x}) for x in lines]); sync(at); return state()
end = T + timedelta(minutes=4)
ok("waiting in MT4", go({"kind": 2 + 1})["result"] == "waiting" and state()["lots"] == 0.5)
ok("found without a receipt", go({"kind": 3}, receipt=False)["ticket"] == 77)
ok("filled", go({"kind": 1})["result"] == "entered")
got = go({"kind": 1, "live": False, "comment": "zj[sl]", "closed": end, "close": 1.2871, "money": -5200})
ok("stopped, with the spread", got["result"] == "stop" and got["r"] == -1.05 and got["money"] == -5200 and got["state"] == "closed")
ok("the candles do not decide a demo order", s.show_feedback("GBPUSD#", market=lambda x, d: chart5(FLAT, HIT, (1.284, 1.2809)))["text"].count("デモ注文 #77 0.5ロット 損益 -5,200") == 1 and state()["result"] == "stop")
ok("target", go({"kind": 1, "live": False, "closed": end, "close": 1.281, "money": 9000})["result"] == "target" and state()["r"] == 2.0)
ok("closed by hand", go({"kind": 1, "live": False, "closed": end, "close": 1.284, "money": 2000})["result"] == "closed" and state()["r"] == 0.5)
ok("MT4 let it expire", go({"kind": 3, "live": False, "comment": "cancelled", "closed": end})["result"] == "expired" and state()["r"] is None)
go({"kind": 3}, at=T + timedelta(minutes=61)); ok("past its time: cancel is asked once", [c[0] for c in sentto()] == ["cancel"] and (sync(T + timedelta(minutes=62)), len(sentto()))[1] == 1)
ok("other people's orders are not mine", go({"kind": 1, "magic": 2602})["state"] == "placed")
go({"kind": 1}); name = state()["order_id"]
with s.database() as db: o.switch(db, "flat")
def again(at, kind=1): ea(at, line(name, kind)); sync(at); return [c[0] for c in sentto()]
ok("flat closes a filled order and stops new ones", again(T + timedelta(minutes=6)) == ["close"] and not o.enabled(s.database()))
ok("asked once while waiting", again(T + timedelta(minutes=7)) == ["close"])
answer("error\t136\tclose"); ok("refused by MT4: asked again", again(T + timedelta(minutes=8)) == ["close"])
[f.unlink() for f in (o.FOLDER / "commands").glob("*.txt")]
ok("command lost: asked again", again(T + timedelta(minutes=21)) == ["close"])
answer("ok\t77"); ea(T + timedelta(minutes=22), line(name, 1, live=False, closed=T + timedelta(minutes=22), close=1.284)); sync(T + timedelta(minutes=22))
ok("done when MT4 says so", state()["state"] == "closed" and not sentto())
with s.database() as db: o.switch(db, "on")
go({"kind": 3}); name = state()["order_id"]
with s.database() as db: o.switch(db, "flat")
ok("flat also removes a pending order", again(T + timedelta(minutes=6), 3) == ["close"])
commands = o.FOLDER / "commands"; [f.unlink() for f in commands.glob("*")]; commands.rmdir()
with s.database() as db: o.switch(db, "on"); o.switch(db, "flat")
try: again(T + timedelta(minutes=7), 3); broke = False
except OSError: broke = True
commands.mkdir(); ok("a failing send does not undo the stop", broke and not o.enabled(s.database()) and again(T + timedelta(minutes=8), 3) == ["close"])
with s.database() as db: o.switch(db, "on")
ok("on ends it", not o.flattening(s.database()))
with s.database() as db: o.switch(db, "off")
clean()

# ---- notices for Discord
import json
noon = datetime(2027, 3, 3, 4, 25, tzinfo=timezone.utc)  # a Wednesday, with no plans of other tests near it
def put_plan(trader, symbol, at, ways, scenario="W1もD1も下向き。戻りを待つ。"):
    with s.database() as db:
        db.execute("INSERT INTO plans VALUES(?,?,?,?,?,1,0,'ok','[]',?,'x')", (f"N-{trader}-{symbol}-{at}", symbol, trader, at.isoformat(), at.isoformat(),
                   json.dumps({"directions": dict(zip(("W1", "D1", "H4", "H1"), ways)), "scenario": scenario})))
put_plan("claude", "GBPUSD#", noon - timedelta(hours=6), ["up"] * 4)
put_plan("claude", "GBPUSD#", noon - timedelta(minutes=9), ["down", "down", "neutral", "up"])
note = s.directions_text({}, now=noon)
ok("directions with the first sentence", "`GBPUSD# ` W1↓ D1↓ H4→ H1↑\n> W1もD1も下向き\n" in note["text"] and note["send"] == 1 and "03/03 13:25 JST" in note["text"])
ok("a missing plan is named", note["text"].count("今回は作れませんでした") == 5)
ok("a run without any plan is told too", s.directions_text({}, now=noon + timedelta(hours=6))["send"] == 1)
ok("silent at the weekend", s.directions_text({}, now=datetime(2027, 3, 6, 4, 25, tzinfo=timezone.utc))["send"] == 0)
for t_ in s.TRADERS:
    for x_ in s.SYMBOLS: put_plan(t_, x_, noon - timedelta(minutes=5), ["up"] * 4, "長" * 500)
ok("it fits into one message", len(s.directions_text({}, now=noon)["text"]) < 1900)
with s.database() as db: db.execute("delete from plans where id like 'N-%'")
asked_ = []
def moving(count): return lambda path, post=False, seconds=0: asked_.append(path) or {"count": count, "message": "USDJPY 大きく動いた"}
ok("a sharp move is sent", s.moves_text({}, fetch=moving(1)) == {"text": "⚡ 急な値動き\nUSDJPY 大きく動いた", "send": 1} and asked_ == ["/collect", "/market-moves/check"])
ok("no move, no message", s.moves_text({}, fetch=moving(0))["send"] == 0)

# ---- RSI and ATR for muse
import indicators as ind
def wave(closes): return [{"open_time": f"t{i:03}", "close": c, "high": c + 1, "low": c - 1} for i, c in enumerate(closes)]
ok("too few bars", ind.rsi(wave(range(14))) == [None] * 14 and ind.atr(wave(range(14))) == [None] * 14)
ok("RSI at its ends", ind.rsi(wave(range(30)))[-1] == 100 and ind.rsi(wave(range(30, 0, -1)))[-1] == 0 and ind.rsi(wave([5] * 30))[-1] == 50)
wilder = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00]
ok("RSI of a known example", round(ind.rsi(wave(wilder))[14], 1) == 70.5 and round(ind.rsi(wave(wilder))[15], 1) == 66.2)
ok("ATR counts gaps", ind.atr(wave([5] * 20))[-1] == 2 and abs(ind.atr(wave([5] * 20 + [8]))[-1] - (13 * 2 + 4) / 14) < 1e-9)
def long5():
    c = chart5(FLAT, FLAT); at = lambda i, m: (T - timedelta(minutes=m * i)).isoformat()
    c["bars"] = {**c["bars"], **{f: [{**bar, "open_time": at(i, m), "close": 1.28 + i % 3 * 0.0001} for i in range(90)] for f, m in (("M5", 5), ("M15", 15), ("H1", 60), ("H4", 240))}}
    return c
shown = s.show_market("GBPUSD#", market=lambda x, d: long5(), now=T)["text"]
ok("muse gets them on the short frames", shown.count("RSI14,ATR14") == 4 and "H4 RSI " in shown and "H4 直近の折り返し" not in shown and "短期の目安" in shown and "M5 RSI " in shown and "pips" in shown.split("### W1")[0])
ok("every short row has them", all(len(r.split(",")) == 9 for r in shown.split("### M5")[1].split("\n\n")[0].splitlines()[1:]))
def zig(*closes, **kw): return [{**b, "is_closed": True, "open_time": f"2026-12-16T{i // 12:02}:{i % 12 * 5:02}:00+00:00"} for i, b in enumerate(wave(closes))]
hill = zig(*range(1, 11), 9, 8, 7, 6, 7, 8, 9)
ok("turns", ind.swings(hill, "high") == [9] and ind.swings(hill, "low") == [13])
ok("a turn needs three bars after it", ind.swings(hill[:12], "high") == [] and ind.swings(hill[:13], "high") == [9])
ok("the open candle is no proof", ind.swings([*hill[:12], {**hill[12], "is_closed": False}], "high") == [])
ok("a turn that was passed is left out", "高値 なし／" in ind.told("M5", zig(*range(1, 11), 9, 8, 7, 6, 8, 10, 12), [None] * 17)[0] and "00:45 11／" in ind.told("M5", hill, [None] * 17)[0])
two = zig(*range(1, 11), 9, 8, 7, 8, 9, 10, 11, 10, 9, 8); weak = [50] * 20; weak[9], weak[16] = 70, 60
ok("divergence", ind.divergence(two, weak, "high") == (9, 16) and "上げの勢いが弱い（高値 11 → 12、RSI 70.0 → 60.0）" in ind.told("M5", two, weak)[1])
weak[16] = 75; ok("no divergence when the RSI goes along", ind.divergence(two, weak, "high") is None and ind.told("M5", two, weak)[1].endswith("なし"))
weak[16] = 60; ok("an old one does not count", ind.divergence(two, weak, "high", recent=3) is None)
ok("muse reads both", all(w in shown for w in ("M5 直近の折り返し", "M15 直近の折り返し", "M15 RSIのダイバージェンス")))
ok("the plans do not change", "RSI" not in s.market_text(long5(), T))

# ---- looking after open positions: sold at 1.285, first stop 1.287 (1R = 0.002), target 1.281
import positions as pos
with s.database() as db: o.switch(db, "on")
def hold(close, at=T + timedelta(minutes=5), **kw):  # a filled sell, with the price now
    go({"kind": 1, "close": close}, at=at); quote(close, at, **kw); return state()
def quote(close, at, sl=1.287, **kw):
    ea(at, line(state()["order_id"], 1, close=close, sl=sl), **{"bid": close - 0.0001, "ask": close, **kw}); sync(at)
def wish(at=T + timedelta(minutes=5), reply=None, chart=None, market=None, **kw):
    def run():
        for _ in range(60):
            if sentto(): return answer(reply)
            time.sleep(0.05)
    t = Thread(target=run) if reply else None
    if t: t.start()
    got = s.take_position({"signalId": state()["signal_id"], "currentStop": state()["sl"], "reason": "建値まで上げて守る", **kw}, market=market or (lambda x, d: chart or chart5(FLAT, FLAT)), now=at, wait=5 if reply else 0)
    if t: t.join()
    return got
moves = lambda: [dict(m) for m in s.database().execute("select * from moves order by id")]
hold(1.284)
ok("the best R so far is kept", state()["best"] == 0.5 and state()["sl"] == 1.287)
got = wish(action="show")
ok("show", state()["signal_id"] in got["text"] and "+0.50R" in got["text"] and "SL：動かせる" in got["text"] and "途中決済：できる。方針は崩れていない" in got["text"] and not moves() and not sentto())
got = wish(action="show", chart=long5())["text"]
ok("the stop measured by the ATR", "今の価格からSLまで 30.0pips、利確まで 30.0pips（M15のATR 20.0pipsの 1.5倍と 1.5倍" in got)
hold(1.286); got = wish(action="move", stop=1.2865, reply="ok\t77")
ok("a stop may move at any time, also while losing", got["status"] == "done" and moves()[-1]["r"] == -0.5)
hold(1.2829); quote(1.2842, T + timedelta(minutes=5))
ok("the best R stays", state()["best"] == 1.05)
ok("never wider", "損失が減る方向" in wish(action="move", stop=1.288)["text"] and "損失が減る方向" in wish(action="move", stop=1.287)["text"] and not sentto())
ok("not beyond the price", "近すぎる" in wish(action="move", stop=1.2842)["text"] and not sentto())
ok("old EA", (quote(1.2842, T + timedelta(minutes=5), version="1.003"), "EAが古く" in wish(action="move", stop=1.285)["text"])[1] and not sentto())
ok("MT4 off", (quote(1.2842, T + timedelta(minutes=5), ready="0"), "自動売買がオフ" in wish(action="move", stop=1.285)["text"])[1] and not sentto())
quote(1.2842, T + timedelta(minutes=5))
got = wish(action="move", stop=1.285, currentStop=1.2869)
ok("a decision on an old stop is stopped, and the state now is told", got["status"] == "refused" and "読んだ後にSLが変わっている" in got["text"] and "# 今の状態" in got["text"] and "今のSL 1.287" in got["text"] and not sentto())
ok("closing too", "読んだ後にSLが変わっている" in wish(action="close", currentStop=1.2869)["text"] and not sentto())
for name, kw in (("no stop read", {"currentStop": None}), ("no reason", {"reason": ""}), ("no price", {"stop": None}), ("unknown position", {"signalId": "S1"}), ("unknown action", {"action": "open"})):
    ok("bad wish: " + name, refused("invalid_request", lambda kw=kw: wish(**{"action": "move", "stop": 1.285, **kw})))
wish(action="move", stop=1.285); c = sentto()[0]
ok("the command is what the EA reads", c == ["modify", state()["order_id"], "2601", "1.28500", str(int((T + timedelta(minutes=5)).timestamp()))])
ok("one wish at a time", "返事を待っている" in wish(action="move", stop=1.2849)["text"] and len(sentto()) == 1 and "返事を待っている" in wish(action="show")["text"])
[f.unlink() for f in (o.FOLDER / "commands").glob("*.txt")]; quote(1.2842, T + timedelta(minutes=6), sl=1.285)
ok("a lost receipt is seen in the report", [m["status"] for m in moves() if m["new"] == 1.285][-1] == "done" and state()["sl"] == 1.285)
hold(1.2829); wish(action="move", stop=1.285); [f.unlink() for f in (o.FOLDER / "commands").glob("*.txt")]; quote(1.2842, T + timedelta(minutes=18))
ok("no answer ends the wish", moves()[-1]["status"] == "failed")
hold(1.2829); got = wish(action="move", stop=1.285, reply="error\ttoo_close_to_price\t")
ok("MT4 refuses a move", got["status"] == "refused" and "近すぎる" in got["text"] and moves()[-1]["status"] == "failed")
got = wish(action="move", stop=1.2845, reply="ok\t77")
ok("the answer brings the state now", "# 今の状態" in got["text"] and "保有ポジション 1件" in got["text"])
ok("a stop moves", got["status"] == "done" and "1.287 から 1.2845" in got["text"] and moves()[-1]["r"] == 1.05)
ok("MT4's answer counts before its next report", "今のSL 1.2845" in got["text"] and state()["sl"] == 1.287)
ok("so an overlapping run is stopped at once", "読んだ後にSLが変わっている" in wish(action="move", stop=1.2848, currentStop=1.287)["text"] and not sentto())
quote(1.2842, T + timedelta(minutes=6), sl=1.2845)
ok("then only further", "損失が減る方向" in wish(T + timedelta(minutes=6), action="move", stop=1.2850)["text"])
out = T + timedelta(minutes=7)
ea(out, line("zj[sl]", 1, live=False, closed=out, close=1.2845, sl=1.2845, money=900)); sync(out)
ok("out at the moved stop", state()["result"] == "trail" and state()["r"] == 0.25 and state()["state"] == "closed")
ok("not judged yet", "まだ決まっていない" in s.show_feedback("GBPUSD#", market=lambda x, d: chart5(FLAT, FLAT))["text"])
b5 = lambda minute, low, high, **kw: {"open_time": (T.replace(minute=0, second=0) + timedelta(minutes=minute)).isoformat(), "open": 1.2845, "low": low, "high": high, "close": 1.284, "is_closed": True, **kw}
def later_bars(*bars):
    c = chart5(FLAT, FLAT); first = T.replace(minute=0, second=0); start = int((out - first).total_seconds() // 300) * 5
    c["bars"]["M5"] = [b5(start - 5, 1.28, 1.29), *(b5(start + 5 * i, *x) for i, x in enumerate(bars))]; return c
K = lambda *bars: pos.without({"action": "sell", "stop": 1.287, "target": 1.281}, 1.285, out, later_bars(*bars)["bars"]["M5"])
ok("without the move: target", K((1.283, 1.285), (1.2809, 1.284)) == 2.0)
ok("without the move: stop", K((1.283, 1.2871)) == -1.0 and K((1.2809, 1.2871)) == -1.0)
ok("without the move: open", K((1.283, 1.285)) is None)
ok("candles that start too late decide nothing", pos.without({"action": "sell", "stop": 1.287, "target": 1.281}, 1.285, out, [b5(600, 1.28, 1.29)]) is None)
friday = datetime(2026, 12, 18, 19, 45, tzinfo=timezone.utc)
ok("the weekend ends it", pos.without({"action": "sell", "stop": 1.287, "target": 1.281}, 1.285, friday, [
    {"open_time": (friday + timedelta(minutes=5 * i)).isoformat(), "open": 1.284, "low": 1.283, "high": 1.285, "close": 1.284, "is_closed": True} for i in range(3)]) == 0.5)
s.show_check("GBPUSD#", market=lambda x, d: later_bars((1.2809, 1.284)), now=out); text = s.show_feedback("GBPUSD#", market=closed_market)["text"]
ok("feedback tells the story", "SLを 1.287 → 1.2845" in text and "何もしなかった場合：+2.00R" in text and "実際は +0.25R" in text and state()["kept"] == 2.0)
with s.database() as db:
    paper = meetings.material(db) if "meetings" in globals() else s.meetings.material(db)
ok("the meeting sees it", "1件、実際の合計 +0.25R、何もしなかった場合の合計 +2.00R" in paper and "動かしたSLで決済" in paper)
shown = s.page.collect(s.database(), [], ["GBPUSD#"], T)["signals"][-1]
ok("the page has it", shown["kept"] == 2.0 and shown["sl"] == 1.2845 and [m["new"] for m in shown["moves"]] == [1.2845])
hold(1.284); got = wish(action="close", reply="ok\t77", market=closed_market)
ok("closing is free, also while the plan holds and without candles", got["status"] == "done" and moves()[-1]["r"] == 0.5)
ok("closed at once, before the next report", "保有ポジション 0件" in got["text"] and refused("invalid_request", lambda: wish(action="close")))
hold(1.284)
ok("but it needs a reason", refused("invalid_request", lambda: wish(action="close", reason="")))
hold(1.284); ok("show without candles", "確かめられない" in wish(action="show", market=closed_market)["text"])
ea(T + timedelta(minutes=5), line(state()["order_id"], 1, close=1.284), ready="0"); ok("no closing while MT4 is off", "自動売買がオフ" in wish(action="close")["text"] and not sentto())
quote(1.284, T + timedelta(minutes=5))
with s.database() as db:
    base = dict(db.execute("select p.* from plans p join signals s on s.plan_id=p.id").fetchone())
    flip = {**base, "id": "Pflip", "created": (T + timedelta(minutes=1)).isoformat(), "expires": (T + timedelta(hours=9)).isoformat(),
            "plan": __import__("json").dumps({**PLAN, "stance": "stand_aside", "zones": []})}
    db.execute(f"insert into plans({','.join(flip)}) values({','.join('?' * len(flip))})", list(flip.values()))
ok("a plan that only waits does not break it", "崩れていない" in wish(action="show")["text"])
with s.database() as db: db.execute("update plans set plan=? where id='Pflip'", (__import__("json").dumps({**PLAN, "stance": "buy_only"}),))
ok("show says that the plan broke", "崩れた（Claudeの新しい方針" in wish(action="show")["text"])
got = wish(action="close", reply="ok\t77")
ok("closing when the plan turned", got["status"] == "done" and "決済しました" in got["text"])
ea(out, line(state()["order_id"], 1, live=False, closed=out, close=1.2871, money=900)); sync(out)
ok("an asked close near the stop is not called a stop", state()["result"] == "closed")
with s.database() as db: db.execute("delete from plans where id='Pflip'")
hold(1.2829); wish(action="move", stop=1.285)
[f.unlink() for f in (o.FOLDER / "commands").glob("*.txt")]
ea(out, line("zj[tp]", 1, live=False, closed=out, close=1.281, money=9000)); sync(out)
ok("ended before the move", moves()[-1]["status"] == "failed" and state()["result"] == "target")
with s.database() as db: o.switch(db, "off")
clean()

# ---- the daily look back
asked = []
def mind(trader, prompt, deadline, schema=None):
    asked.append((trader, prompt)); return {"assessment": "評価 " + trader, "lessons": ["一", " ", "二", "三", "四"]}
H = "振り返りの指示" * 40
look = lambda **kw: s.review({"symbol": "GBPUSD#", "instructions": H, **kw}, ask=mind, market=closed_market, now=T + timedelta(hours=1))
ok("a summary needs reviews", refused("no_reviews", look))
ok("at most three lessons", look(trader="claude")["lessons"] == 3 and look(trader="codex")["lessons"] == 3)
ok("it sees the plan and the records, not the other one", plan["id"] in asked[1][1] and "評価 claude" not in asked[1][1] and "market_data_stale" in asked[1][1])
ok("the summary sees both", "まとめ" in look()["text"] and "評価 claude" in asked[2][1] and "評価 codex" in asked[2][1])
ok("nothing new, nothing to review", "振り返りはありません" in look(trader="claude")["text"] and len(asked) == 3)
ok("feedback shows the summary", "次に生かすこと" in s.show_feedback("GBPUSD#", market=closed_market)["text"] or datetime.now(timezone.utc) - T > timedelta(days=7))
seen = []
s.make({"symbol": "GBPUSD#", "trader": "claude", "instructions": "x" * 600}, ask=lambda t, p, d: seen.append(p) or PLAN, market=lambda x, d: CHART, now=T + timedelta(hours=2))
ok("the next plan reads it", "前回の振り返り" in seen[0] and "1. 一" in seen[0])
s.make({"symbol": "GBPUSD#", "trader": "claude", "instructions": "x" * 600}, ask=lambda t, p, d: seen.append(p) or PLAN, market=lambda x, d: CHART, now=T + timedelta(days=9))
ok("an old one is not used", "前回の振り返り" not in seen[1])

# ---- the meeting about rules of thumb
import meetings as mt
clean(); M = T + timedelta(days=1); asked.clear()
def trade(i, r, at):
    with s.database() as db:
        db.execute("insert into signals values(?,?,?,'sell','limit',1.285,1.287,1.281,?,?,'戻り売り',1.28,'accepted','[]',?,?,?)",
                   (f"m{i}", at.isoformat(), "GOLD#" if i % 2 else "GBPUSD#", at.isoformat(), plan["id"], "target" if r > 0 else "stop", r, at.isoformat()))
votes = {"claude": ["adopt", "adopt", "reject"], "codex": ["adopt", "hold", "reject"]}
def member(trader, prompt, deadline, schema=None):
    asked.append((trader, prompt))
    if schema is mt.PROPOSE: return {"opinion": "意見 " + trader, "rules": [{"text": "規則 " + trader + str(i), "evidence": "3件"} for i in range(2 if trader == "claude" else 1)]}
    return {"answer": "反論 " + trader, "votes": [{"no": i, "vote": v, "reason": "r"} for i, v in enumerate(votes[trader], 1)]}
meet = lambda stage, trader=None, at=M: s.meeting(stage, {"trader": trader, "instructions": H}, ask=member, now=at)
for i in range(9): trade(i, 2.0 if i % 3 else -1.0, T + timedelta(hours=2, minutes=i))
ok("nine trades: no meeting, no AI", all("9/10" in meet(x, "claude")["text"] for x in ("propose", "vote", "close")) and not asked)
trade(9, 2.0, T + timedelta(hours=3))
ok("a vote needs both proposals", (meet("propose", "claude"), refused("not_everyone_spoke", lambda: meet("vote", "claude")))[1])
ok("the first round does not show the other one", "意見 claude" not in (meet("propose", "codex"), asked[-1][1])[1] and "10件、勝ち 7件、合計 +11.00R" in asked[-1][1] and "GOLD#：5件" in asked[-1][1])
meet("vote", "claude")
ok("the second round shows both", "意見 codex" in asked[-1][1] and "3. [ChatGPTの新しい案] 規則 codex0" in asked[-1][1])
ok("nothing is decided on one vote", refused("not_everyone_spoke", lambda: meet("close")) and not mt.living(s.database()))
trade(10, -1.0, M + timedelta(seconds=30))  # decided while they talk
meet("vote", "codex")
with s.database() as db: mt.say(db, "propose", "codex", {"opinion": "別", "rules": [{"text": "別の案", "evidence": "0件"}]}, M + timedelta(seconds=40))
ok("a proposal made again makes the votes void", refused("not_everyone_spoke", lambda: meet("close")))
with s.database() as db: db.execute("delete from talks where body like '%別の案%'")
got = meet("close", at=M + timedelta(minutes=3))["text"]
state_of = lambda: [tuple(r) for r in s.database().execute("select text, state from rules order by id")]
ok("only what both adopt is adopted", state_of() == [("規則 claude0", "adopt"), ("規則 claude1", "hold"), ("規則 codex0", "reject")] and "採用" in got)
ok("the next meeting starts from zero, with the late trade", "1/10" in meet("propose", "claude", M + timedelta(hours=1))["text"])
ok("feedback and review see the rule", "1. 規則 claude0" in s.show_feedback("GBPUSD#", market=closed_market)["text"])
seen.clear(); s.make({"symbol": "GBPUSD#", "trader": "claude", "instructions": "x" * 600}, ask=lambda t, p, d: seen.append(p) or PLAN, market=lambda x, d: CHART, now=M + timedelta(hours=2))
ok("a plan for another symbol gets it too", (s.make({"symbol": "USDJPY#", "trader": "claude", "instructions": "x" * 600}, ask=lambda t, p, d: seen.append(p) or PLAN, market=lambda x, d: CHART, now=M + timedelta(hours=2)), "規則 claude0" in seen[1])[1])
ok("the next plan gets the rule, not the held one", "規則 claude0" in seen[0] and "規則 claude1" not in seen[0])
for i in range(11, 20): trade(i, -1.0, M + timedelta(hours=3, minutes=i))
M2 = M + timedelta(days=1); votes.update(claude=["hold", "adopt", "reject", "reject", "reject"], codex=["reject", "adopt"])
for x in ("propose", "vote"):
    for who in ("claude", "codex"): meet(x, who, M2)
ok("rejected ones are shown as rejected", "- 規則 codex0" in asked[-1][1])
meet("close", at=M2)
ok("a rule can fall, a held one can rise, a missing vote holds", state_of()[:2] == [("規則 claude0", "hold"), ("規則 claude1", "adopt")] and {x[1] for x in state_of()[3:]} == {"hold"})

# ---- directions on MT4 and the daily copy
import daily as dl
dl.CHARTS, dl.COPIES = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
ask_plan = lambda p: lambda t, prompt, d: p
ways = lambda: (dl.CHARTS / "Chart-GBPUSD" / "forecast-codex.tsv").read_text().strip().split("\t")
go_plan = lambda p, at: s.make({"symbol": "GBPUSD#", "trader": "codex", "instructions": "x" * 600}, ask=ask_plan(p), market=lambda x, d: CHART, now=at)
ok("no chart folder: the plan is still made", go_plan(PLAN, T - timedelta(hours=1))["status"] == "ok")
(dl.CHARTS / "Chart-GBPUSD").mkdir()
WAYS = {"W1": "up", "D1": "down", "H4": "neutral", "H1": "up"}
N = T + timedelta(minutes=5); go_plan({**PLAN, "directions": WAYS}, N)
ok("directions in the order MT4 reads", ways() == ["2", "GBPUSD#", str(int((N + timedelta(minutes=370)).timestamp())), "down", "up", "neutral", "up"])
ok("also for a refused plan", refused("plan_rejected", lambda: go_plan({**PLAN, "validHours": 0, "directions": {**WAYS, "D1": "up"}}, N + timedelta(minutes=1))) and ways()[3] == "up")
called = []
ok("closed market: no AI", refused("market_closed", lambda: s.make({"symbol": "GBPUSD#", "trader": "codex", "instructions": "x" * 600}, ask=lambda *a: called.append(1), market=lambda x, d: CHART, now=datetime(2026, 12, 18, 22, 15, tzinfo=timezone.utc))) and not called)
early, morning = datetime(2026, 12, 16, 21, 59, tzinfo=timezone.utc), datetime(2026, 12, 16, 22, 1, tzinfo=timezone.utc)
ok("a copy after 7:00, once a day", dl.copy(s.DB, early) is None and dl.copy(s.DB, morning).name == "fx-strategy-2026-12-17.sqlite3" and dl.copy(s.DB, morning) is None)
import sqlite3
count = lambda f: sqlite3.connect(f).execute("select count(*) from plans").fetchone()[0]
ok("the copy has the records", count(dl.COPIES / "fx-strategy-2026-12-17.sqlite3") == count(s.DB) > 0)
for i in range(1, 33): dl.copy(s.DB, morning + timedelta(days=i))
ok("thirty are kept, nothing half-made", len(list(dl.COPIES.iterdir())) == 30)
old = sqlite3.connect(":memory:"); old.row_factory = sqlite3.Row
old.execute("CREATE TABLE rules(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, changed TEXT NOT NULL, symbol TEXT NOT NULL, author TEXT NOT NULL, text TEXT NOT NULL, evidence TEXT NOT NULL, state TEXT NOT NULL, votes TEXT NOT NULL)")
old.execute("CREATE TABLE talks(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, symbol TEXT NOT NULL, stage TEXT NOT NULL, author TEXT NOT NULL, body TEXT NOT NULL)")
old.execute("insert into rules values(1,'a','a','GBPUSD#','claude','前の規則','e','adopt','{}')")
mt.table(old); mt.table(old); mt.say(old, "propose", "claude", {}, T)
ok("tables of the first version are brought over", "前の規則" in mt.rules(old))

# ---- the result page
import page as pg, json as js, re
pg.FOLDER = Path(tempfile.mkdtemp())
W = datetime(2026, 12, 17, 3, tzinfo=timezone.utc)
ok("weeks", pg.name(pg.week(W)) == "FX-Trade-2026-1214-1218.HTML" == pg.name(pg.week(datetime(2026, 12, 20, 14, 59, tzinfo=timezone.utc))) and pg.name(pg.week(datetime(2026, 12, 20, 15, 0, tzinfo=timezone.utc))) == "FX-Trade-2026-1221-1225.HTML")
with s.database() as db: db.execute("insert into replies(created, kind, text) values(?,'report','</script><b>x')", (W.isoformat(),))
def down(*a, **k): raise s.PlanError(503, "x")
read = lambda: js.loads(re.search(r'id="data">(.*?)</script>', (pg.FOLDER / "FX-Trade-2026-1214-1218.HTML").read_text(encoding="utf-8"), re.S).group(1))
ok("made without prices", "読めませんでした" in s.make_page({}, fetch=down, now=W)["text"] and read()["bars"] == {})
feed = lambda path, post=False: {} if post else {"marketContext": {"charts": [{**CHART, "freshness": "stale"}]}}
got = s.make_page({}, fetch=feed, now=W); data = read()
ok("old prices are shown too", data["bars"]["GBPUSD#"]["H1"][-1][0] >= data["bars"]["GBPUSD#"]["H1"][0][0])
ok("text cannot break out of the data", data["replies"][-1]["text"] == "</script><b>x")
ok("the totals match the records", len(data["done"]) == s.database().execute("select count(*) from signals where r is not null and status='accepted'").fetchone()[0] > 0)
ok("nothing half-written stays", [f.name for f in pg.FOLDER.iterdir()] == ["FX-Trade-2026-1214-1218.HTML"])

ok("every timeframe is there", set(data["bars"]["GBPUSD#"]) == {"M5", "M15", "H1", "H4", "D1"})
# ---- the public page and the day's text
import base64
out = s.public_page({"file": got["file"], "sha": "abc"}); html = base64.b64decode(out["content"]).decode()
open_data = js.loads(re.search(r'id="data">(.*?)</script>', html, re.S).group(1))
ok("the public page leaves Muse's replies out", open_data["replies"] == [] and open_data["public"] and len(open_data["plans"]) == len(data["plans"]) and out["sha"] == "abc" and data["replies"])
ok("no private address in the commit", all(out[k]["email"].endswith("@users.noreply.github.com") for k in ("author", "committer")))
ok("a first page has no old version", "sha" not in s.public_page({"file": got["file"], "sha": ""}))
for bad in ("../plans.sqlite3", "FX-Trade-2026-1214-1218.HTML/../x", None):
    try: s.public_page({"file": bad}); ok("only result pages go out", False)
    except s.PlanError as e: ok("only result pages go out", e.status == 400)
with s.database() as db:
    db.execute("delete from signals"); db.execute("delete from orders"); db.execute("delete from moves"); db.execute("delete from plans")
    for who in ("claude", "codex"): db.execute("insert into plans(id,symbol,trader,created,expires,price,status,problems,plan,instructions) values(?,'GOLD#',?,'2026-12-01T00:00:00+00:00','2026-12-01T06:00:00+00:00',1,'ok','[]','{}','x')", ("D" + who, who))
    for i, (closed, r, who, result) in enumerate((("2026-12-16T14:59:00+00:00", 2.0, "claude", "target"), ("2026-12-16T15:01:00+00:00", -1.0, "codex", "stop"), ("2026-12-17T15:00:00+00:00", 5.0, "claude", "target"), (None, None, "codex", "entered"))):
        db.execute("insert into signals(id,created,symbol,action,reason,price,status,problems,result,r,closed,plan_id) values(?,'2026-12-16T03:00:00+00:00','GOLD#','sell','x',1,'accepted','[]',?,?,?,?)", (f"D{i}", result, r, closed, "D" + who))
t = s.day_text({}, now=datetime(2026, 12, 17, 15, 8, tzinfo=timezone.utc))
ok("only the day in Japan is counted", t["active"] and "12/17（木）" in t["text"] and "結果：−1.00R　1戦0勝" in t["text"] and "途中" not in t["text"] and "保有中：GOLD 売り" in t["text"])
ok("the total goes up to that day", "通算：+1.00R　2戦1勝（Claudeの方針 +2.00R、ChatGPTの方針 −1.00R）" in t["text"])
ok("a day with nothing is quiet", not s.day_text({}, now=datetime(2026, 12, 20, 15, 8, tzinfo=timezone.utc))["active"])
ok("the running day says so", "途中まで" in s.day_text({}, now=datetime(2026, 12, 17, 5, tzinfo=timezone.utc))["text"])
print(passed, "passed")
