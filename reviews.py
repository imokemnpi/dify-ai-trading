"""The daily look back: both AIs review the same records alone, then one short summary is kept and given to the next plans.

How to review is NOT here: it lives in Dify's knowledge 「FX 振り返りの指示」 and arrives with every request. What is kept here is data
(table reviews). A summary older than a week is not used any more."""
import json
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
SCHEMA = {"type": "object", "properties": {"assessment": {"type": "string"}, "lessons": {"type": "array", "items": {"type": "string"}}},
          "required": ["assessment", "lessons"], "additionalProperties": False}
MAX_LESSONS, LONGEST, KEEP = 3, timedelta(days=4), timedelta(days=7)
NAMES = {"claude": "Claude", "codex": "ChatGPT", "summary": "まとめ"}


def table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, symbol TEXT NOT NULL,
        author TEXT NOT NULL, assessment TEXT NOT NULL, lessons TEXT NOT NULL)""")


def since(db, symbol, now):
    """Records after the last summary, at most four days (a weekend and a day off)."""
    last = db.execute("SELECT max(created) FROM reviews WHERE symbol=? AND author='summary'", (symbol,)).fetchone()[0]
    return max(last or "", (now - LONGEST).isoformat())


def text(author, assessment, lessons, created):
    at = datetime.fromisoformat(created).astimezone(JST)
    return "\n".join([f"## 振り返り：{NAMES[author]}（{at:%m/%d %H:%M}）", assessment, "", "次に生かすこと："]
                     + ([f"{i}. {x}" for i, x in enumerate(lessons, 1)] or ["なし（まだ判断できるだけの記録がない）"]))


def shown(row):
    return text(row["author"], row["assessment"], json.loads(row["lessons"]), row["created"])


def save(db, symbol, author, answer, now):
    assessment = answer["assessment"].strip()[:3000]
    lessons = [x.strip()[:300] for x in answer["lessons"] if x.strip()][:MAX_LESSONS]
    db.execute("INSERT INTO reviews(created, symbol, author, assessment, lessons) VALUES(?,?,?,?,?)",
               (now.isoformat(), symbol, author, assessment, json.dumps(lessons, ensure_ascii=False)))
    return {"text": text(author, assessment, lessons, now.isoformat()), "lessons": len(lessons)}


def latest(db, symbol, now):
    """The last summary as text, or an empty string."""
    row = db.execute("SELECT * FROM reviews WHERE symbol=? AND author='summary' AND created>? ORDER BY id DESC LIMIT 1",
                     (symbol, (now - KEEP).isoformat())).fetchone()
    return shown(row) if row else ""


def fresh(db, symbol, now):
    """The newest review of each AI after the last summary (two hours at most), for the next summary."""
    start = max(since(db, symbol, now), (now - timedelta(hours=2)).isoformat())
    rows = db.execute("SELECT * FROM reviews WHERE id IN (SELECT max(id) FROM reviews WHERE symbol=? AND author!='summary' AND created>? "
                      "GROUP BY author) ORDER BY author", (symbol, start)).fetchall()
    return [shown(r) for r in rows]
