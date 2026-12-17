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
