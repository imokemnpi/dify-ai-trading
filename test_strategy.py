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
print(passed, "passed")
