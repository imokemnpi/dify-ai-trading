"""Two small chores next to the plans: the AI directions on the MT4 charts, and a copy of all records every day."""
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

CHARTS = Path(os.environ.get("FX_CHART_DIR", "/charts"))  # MT4's exchange folder, one folder for each chart
COPIES = Path(os.environ.get("FX_BACKUP_DIR", "/backup"))
JST = timezone(timedelta(hours=9))
SHOWN = timedelta(hours=6, minutes=10)  # the next plans come after 6 hours; MT4 shows "-" when a direction is older
KEEP = 30  # copies
FILES = {"claude": "forecast.tsv", "codex": "forecast-codex.tsv"}


def show(trader, symbol, directions, now):
    """Write one row for the MT4 panel: version, symbol, expiry (UTC), D1, H1, H4, W1. A plan never fails because of this."""
    folder = CHARTS / ("Chart-" + symbol.strip("#"))
    row = "\t".join(["2", symbol, str(int((now + SHOWN).timestamp())), *(directions[k] for k in ("D1", "H1", "H4", "W1"))]) + "\n"
    temp = folder / (FILES[trader] + ".new")
    try:
        temp.write_text(row, encoding="ascii", newline="\n")
        temp.replace(folder / FILES[trader])
        return True
    except OSError as error:
        print("direction not shown on MT4:", error, flush=True)
        return False


def copy(source, now):
    """One copy for each day in Japan, made after 7:00 (after the review and the meeting) or when the service is next running."""
    local = now.astimezone(JST)
    target = COPIES / f"fx-strategy-{local:%Y-%m-%d}.sqlite3"
    if local.hour < 7 or target.exists():
        return None
    temp = target.with_suffix(".part")
    temp.unlink(missing_ok=True)
    with closing(sqlite3.connect(source, timeout=30)) as old, closing(sqlite3.connect(temp)) as new:
        old.backup(new)
        new.execute("PRAGMA journal_mode=DELETE")
        if new.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise OSError("the copy is damaged")
    temp.replace(target)
    for file in sorted(COPIES.glob("fx-strategy-*.sqlite3"))[:-KEEP]:
        file.unlink()
    print("copied", target.name, flush=True)
    return target
