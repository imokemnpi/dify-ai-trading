"""The meeting about rules of thumb: after every 10 decided trades (all symbols together) both AIs propose rules, answer each other and vote.

Nobody sums it up: the program counts the votes. Both "adopt" = the rule is given to every later plan; both "reject" = gone;
anything else is held and voted on again next time. Rules already in use are voted on again too, so one that stops fitting the
results drops out. How to judge is NOT here: it lives in Dify's knowledge 「FX 経験則の会議の指示」."""
import json
from datetime import datetime, timedelta, timezone

import orders

JST = timezone(timedelta(hours=9))
TRADES, PROPOSALS, MOST = 10, 4, 10  # trades for a meeting, new rules from each AI, rules in use
SAME = timedelta(hours=2)  # what was said longer ago belongs to a meeting that did not finish
NAMES = {"claude": "Claude", "codex": "ChatGPT"}
STATES = {"adopt": "採用", "hold": "保留", "reject": "却下"}


def _schema(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


_text = {"type": "string"}
PROPOSE = _schema(opinion=_text, rules={"type": "array", "items": _schema(text=_text, evidence=_text)})
VOTE = _schema(answer=_text, votes={"type": "array", "items": _schema(
    no={"type": "integer"}, vote={"type": "string", "enum": list(STATES)}, reason=_text)})


def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rules(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, changed TEXT NOT NULL,
        author TEXT NOT NULL, text TEXT NOT NULL, evidence TEXT NOT NULL, state TEXT NOT NULL, votes TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS talks(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL,
        stage TEXT NOT NULL, author TEXT NOT NULL, body TEXT NOT NULL)""")
    for name in ("rules", "talks"):  # the first version kept one meeting for each symbol
        if any(c[1] == "symbol" for c in db.execute(f"PRAGMA table_info({name})").fetchall()):
            db.execute(f"ALTER TABLE {name} DROP COLUMN symbol")


def last(db):
    """When the records of the last finished meeting were taken. Trades decided after this belong to the next one."""
    return db.execute("SELECT max(created) FROM talks WHERE stage='closed'").fetchone()[0] or ""


def decided(db, after=""):
    return db.execute("""SELECT s.*, p.trader, p.plan FROM signals s JOIN plans p ON p.id=s.plan_id WHERE s.status='accepted'
        AND s.r IS NOT NULL AND s.closed>? ORDER BY s.closed""", (after,)).fetchall()


def waiting(db):
    """The text that says why there is no meeting yet (empty = it is time)."""
    count = len(decided(db, last(db)))
    return "" if count >= TRADES else f"決着した売買が {count}/{TRADES} 件なので、経験則の会議はまだ開きません。"


def said(db, stage, now):
    """The newest words of each AI at this stage of the running meeting: {author: (created, body)}."""
    rows = db.execute("SELECT * FROM talks WHERE stage=? AND created>? ORDER BY id",
                      (stage, max(last(db), (now - SAME).isoformat()))).fetchall()
    return {r["author"]: (r["created"], json.loads(r["body"])) for r in rows}


def say(db, stage, author, body, now):
    db.execute("INSERT INTO talks(created, stage, author, body) VALUES(?,?,?,?)",
               (now.isoformat(), stage, author, json.dumps(body, ensure_ascii=False)))


def clean(answer):
    """The proposal as it is kept: short, and only so many rules."""
    rules = [{"text": r["text"].strip()[:200], "evidence": r["evidence"].strip()[:400]} for r in answer["rules"] if r["text"].strip()]
    return {"opinion": answer["opinion"].strip()[:2000], "rules": rules[:PROPOSALS]}


def living(db):
    return db.execute("SELECT * FROM rules WHERE state IN ('adopt','hold') ORDER BY state, id").fetchall()


def candidates(db, proposals):
    """Everything that is voted on, always in the same order, so that both AIs mean the same thing by a number."""
    out = [{"id": r["id"], "author": r["author"], "text": r["text"], "evidence": r["evidence"], "state": r["state"]} for r in living(db)]
    return out + [{"id": None, "author": a, **rule, "state": None} for a in sorted(proposals) for rule in proposals[a][1]["rules"]]


def listed(items):
    now = {"adopt": "今の経験則", "hold": "保留中"}
    return "\n".join(f"{i}. [{now.get(c['state'], NAMES[c['author']] + 'の新しい案')}] {c['text']}（根拠：{c['evidence']}）"
                     for i, c in enumerate(items, 1)) or "なし"


def tally(rows):
    wins, total = sum(r["r"] > 0 for r in rows), sum(r["r"] for r in rows)
    return f"{len(rows)}件、勝ち {wins}件、合計 {total:+.2f}R、平均 {total / len(rows):+.2f}R" if rows else "0件"


def material(db):
    """The numbers (worked out here, not by an AI), the trades one by one and the daily reviews since the last meeting."""
    start, every = last(db), decided(db)
    new = [r for r in every if r["closed"] > start]
    out = ["# 集計（プログラムの計算。1R＝その売買の損切り幅）"]
    for name, rows in (("今回の分", new), ("これまで全部", every)):
        out.append(f"- {name}：{tally(rows)}")
        for label, key, values in (("", "symbol", {r["symbol"]: r["symbol"] for r in rows}), ("の方針", "trader", NAMES), ("", "action", {"buy": "買い", "sell": "売り"}), ("", "entry_type", {"limit": "指値", "stop": "逆指値"})):
            out += [f"  - {shown}{label}：{tally(part)}" for value, shown in values.items() if (part := [r for r in rows if r[key] == value])]
    touched = db.execute("SELECT s.r, o.kept FROM orders o JOIN signals s ON s.id=o.signal_id WHERE o.kept IS NOT NULL AND s.r IS NOT NULL").fetchall()
    if touched:
        out.append(f"- SLを動かしたか途中で決済した売買（これまで全部）：{len(touched)}件、実際の合計 {sum(t['r'] for t in touched):+.2f}R、"
                   f"何もしなかった場合の合計 {sum(t['kept'] for t in touched):+.2f}R")
    ends = {"stop": "損切り", "target": "利確", "closed": "途中で決済", "trail": "動かしたSLで決済"}
    out.append("\n# 今回の売買（古い順）")
    for r in new[-40:]:
        zones = [z for z in json.loads(r["plan"])["zones"] if z["side"] == r["action"]]
        at = datetime.fromisoformat(r["created"]).astimezone(JST)
        out += [f"- {at:%m/%d %H:%M} {r['symbol']} {'買い' if r['action'] == 'buy' else '売り'} {r['entry']}（損切り {r['stop']}／利確 {r['target']}）"
                f"→ {ends.get(r['result'], r['result'])} {r['r']:+.2f}R　{NAMES[r['trader']]}の方針", f"  - 執行役の理由：{r['reason']}", *orders.story(db, r["id"])]
        out += [f"  - 方針の入る条件：{z['trigger']}" for z in zones]
    rows = db.execute("SELECT * FROM reviews WHERE author='summary' AND created>? ORDER BY id DESC LIMIT 30", (start,)).fetchall()
    out.append("\n# 毎日の振り返りの「次に生かすこと」（まだ確かめていない仮説）")
    out += [f"- {datetime.fromisoformat(r['created']).astimezone(JST):%m/%d} {r['symbol']} {x}" for r in reversed(rows) for x in json.loads(r["lessons"])] or ["なし"]
    gone = db.execute("SELECT text FROM rules WHERE state='reject' ORDER BY changed DESC LIMIT 10").fetchall()
    out += ["\n# 前に却下したもの（新しい根拠がないなら、また出さない）", *([f"- {r['text']}" for r in gone] or ["なし"])]
    return "\n".join(out)


def spoken(proposals):
    return "\n\n".join(f"## {NAMES[a]}の意見\n{proposals[a][1]['opinion']}" for a in sorted(proposals))


def close(db, proposals, votes, now):
    """Count the votes and keep the result. Returns the text for people."""
    items = candidates(db, proposals)
    cast = {a: {v["no"]: v for v in votes[a][1]["votes"]} for a in NAMES}
    used, out = 0, {"adopt": [], "hold": [], "reject": []}
    for i, c in enumerate(items, 1):
        mine = {a: cast[a].get(i, {"vote": "hold", "reason": "投票がなかった"}) for a in NAMES}
        views = {v["vote"] for v in mine.values()}
        state = views.pop() if len(views) == 1 else "hold"
        if state == "adopt":
            used += 1
            state = "adopt" if used <= MOST else "hold"
        kept = json.dumps({a: {"vote": v["vote"], "reason": v["reason"][:400]} for a, v in mine.items()}, ensure_ascii=False)
        if c["id"]:
            db.execute("UPDATE rules SET state=?, votes=?, changed=? WHERE id=?", (state, kept, now.isoformat(), c["id"]))
        else:
            db.execute("INSERT INTO rules(created, changed, author, text, evidence, state, votes) VALUES(?,?,?,?,?,?,?)",
                       (now.isoformat(), now.isoformat(), c["author"], c["text"], c["evidence"], state, kept))
        out[state].append(f"- {c['text']}" + ("（前からの経験則）" if c["state"] == "adopt" else "") + "".join(
            f"\n  - {NAMES[a]}：{STATES[v['vote']]}。{v['reason']}" for a, v in mine.items()))
    # The records were taken when the first one spoke: a trade decided during the meeting counts for the next one.
    say(db, "closed", "program", {"rules": len(items)}, datetime.fromisoformat(min(created for created, _ in proposals.values())))
    text = [f"## 経験則の会議（{now.astimezone(JST):%m/%d %H:%M}）"]
    for state, label in (("adopt", "採用（次の方針づくりから使う）"), ("hold", "保留（次の会議でまた決める）"), ("reject", "却下")):
        text += [f"\n### {label}", *(out[state] or ["なし"])]
    return "\n".join(text)


def rules(db):
    """The rules in use as text, or an empty string."""
    rows = [r for r in living(db) if r["state"] == "adopt"]
    return "\n".join(["## 経験則（ClaudeとChatGPTの2人とも採用したもの）", *(f"{i}. {r['text']}" for i, r in enumerate(rows, 1))]) if rows else ""
