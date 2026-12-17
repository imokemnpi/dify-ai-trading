"""RSI and ATR for muse, worked out as MT4's own indicators do it, so the numbers are the same as on the user's charts.
RSI: Wilder's smoothing. ATR: the plain average of the true ranges. Both take the bars oldest first and give one value for each bar
(None while there are too few bars before it)."""


def rsi(bars, length=14):
    out, up, down = [None] * len(bars), 0.0, 0.0
    for i in range(1, len(bars)):
        step = bars[i]["close"] - bars[i - 1]["close"]
        if i <= length:
            up, down = up + max(step, 0) / length, down + max(-step, 0) / length
        else:
            up, down = (up * (length - 1) + max(step, 0)) / length, (down * (length - 1) + max(-step, 0)) / length
        if i >= length:
            out[i] = 100 - 100 / (1 + up / down) if down else 100.0 if up else 50.0
    return out


def atr(bars, length=14):
    ranges = [None] + [max(b["high"], a["close"]) - min(b["low"], a["close"]) for a, b in zip(bars, bars[1:])]
    return [sum(ranges[i - length + 1:i + 1]) / length if i >= length else None for i in range(len(bars))]


def swings(bars, key, side=3, reach=100):
    """Where the price turned: [index, ...], oldest first. A high (key "high") or low (key "low") that the `side` closed bars before
    and after it did not pass. Only the last `reach` bars count, so a turn is known `side` bars after it happened."""
    sign, out = 1 if key == "high" else -1, []
    closed = [i for i, b in enumerate(bars) if b.get("is_closed")][-reach:]
    for n in range(side, len(closed) - side):
        value = [sign * bars[i][key] for i in closed[n - side:n + side + 1]]
        if value[side] > max(value[:side]) and value[side] >= max(value[side + 1:]):
            out.append(closed[n])
    return out


def divergence(bars, values, key, recent=20):
    """The last two turns, when the price went further and the RSI did not: (older index, newer index), else None."""
    turns, sign = [i for i in swings(bars, key) if values[i] is not None], 1 if key == "high" else -1
    if len(turns) < 2 or turns[-1] < len(bars) - recent:
        return None
    a, b = turns[-2:]
    return (a, b) if sign * (bars[b][key] - bars[a][key]) > 0 and sign * (values[b] - values[a]) < 0 else None


def told(frame, bars, values):
    """The turns that still hold (a stop behind a passed one protects nothing) and the divergence of one frame in words.
    bars: oldest first, values: their RSI."""
    out = []
    for key, name in (("high", "高値"), ("low", "安値")):
        sign = 1 if key == "high" else -1
        found = [f"{bars[i]['open_time'][11:16]} {bars[i][key]}" for i in swings(bars, key)[::-1]
                 if not any(sign * (b[key] - bars[i][key]) > 0 for b in bars[i + 1:])]
        out.append(f"{name} " + ("、".join(found[:3]) or "なし"))
    lines = [f"{frame} 直近の折り返し（まだ抜けていないもの。新しい順、時刻UTC）：" + "／".join(out)]
    seen = []
    for key, name, mean in (("high", "高値", "上げの勢いが弱い"), ("low", "安値", "下げの勢いが弱い")):
        pair = divergence(bars, values, key)
        if pair:
            a, b = pair
            seen.append(f"{mean}（{name} {bars[a][key]} → {bars[b][key]}、RSI {values[a]:.1f} → {values[b]:.1f}）")
    return lines + [f"{frame} RSIのダイバージェンス：" + ("、".join(seen) or "なし")]
