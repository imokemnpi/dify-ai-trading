"""Messages to the trading agent (muse) and its answers. No AI and no orders here.

Messages to muse are written only at home, with this file inside the container; the HTTP service can only read them. So somebody
with the outside key can never give muse an order. What muse writes is a report: data, never an instruction to anybody.

  docker exec -i fx-strategy python /app/messages.py say [days]    the text comes in through standard input (7 days if left out)
  docker exec fx-strategy python /app/messages.py notes | withdraw <id> | replies [how many]
"""
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
KINDS = {"report": "報告", "idea": "気づき", "trouble": "困りごと"}
MAX_TEXT, MAX_DAYS, MAX_REPLIES = 2000, 90, 50  # the last one is per day in Japan, so that a leaked key cannot fill the disk


def table(db):
    db.execute("CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, expires TEXT NOT NULL, text TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS replies(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL)")


def shown(time):
    return datetime.fromisoformat(time).astimezone(JST).strftime("%m/%d %H:%M")


def clean(text):
    text = text.strip() if isinstance(text, str) else ""
    if not 1 <= len(text) <= MAX_TEXT:
        raise ValueError(f"文は1〜{MAX_TEXT}字")
    return text


def say(db, text, days, now):
    if not 1 <= days <= MAX_DAYS:
        raise ValueError(f"日数は1〜{MAX_DAYS}")
    return db.execute("INSERT INTO notes(created, expires, text) VALUES(?,?,?)",
                      (now.isoformat(), (now + timedelta(days=days)).isoformat(), clean(text))).lastrowid


def notes(db, now):
    rows = db.execute("SELECT * FROM notes WHERE expires>? ORDER BY id", (now.isoformat(),)).fetchall()
    text = "\n\n".join(f"### 伝言{r['id']}（{shown(r['created'])}、{shown(r['expires'])}まで有効。日本時間）\n{r['text']}" for r in rows)
    return {"text": text or "新しい伝言はありません。", "count": len(rows)}


def reply(db, body, now):
    """Raises ValueError with the reason when it is not written down."""
    if body.get("kind") not in KINDS:
        raise ValueError("kind: " + " / ".join(KINDS))
    text = clean(body.get("text"))
    day = now.astimezone(JST).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    if db.execute("SELECT count(*) FROM replies WHERE created>=?", (day.isoformat(),)).fetchone()[0] >= MAX_REPLIES:
        raise ValueError(f"返事は1日{MAX_REPLIES}件まで。続きは日本時間の翌日に")
    number = db.execute("INSERT INTO replies(created, kind, text) VALUES(?,?,?)", (now.isoformat(), body["kind"], text)).lastrowid
    return {"text": f"受け取りました（{KINDS[body['kind']]}、番号 {number}）。", "id": number}


def replies(db, limit):
    rows = db.execute("SELECT * FROM replies ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return "\n\n".join(f"### {r['id']} {KINDS[r['kind']]}（{shown(r['created'])}）\n{r['text']}" for r in reversed(rows)) or "返事はまだありません。"


def main(words):
    now, command, value = datetime.now(timezone.utc), words[0] if words else "", words[1] if len(words) > 1 else None
    with closing(sqlite3.connect(os.environ.get("FX_STRATEGY_DB", "/data/plans.sqlite3"), timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        table(db)
        if command == "say":
            print("伝言", say(db, sys.stdin.buffer.read().decode("utf-8"), int(value or 7), now))
        elif command == "notes":
            print(notes(db, now)["text"])
        elif command == "withdraw" and value:
            print("取り消した数", db.execute("UPDATE notes SET expires=? WHERE id=? AND expires>?", (now.isoformat(), int(value), now.isoformat())).rowcount)
        elif command == "replies":
            print(replies(db, int(value or 20)))
        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
