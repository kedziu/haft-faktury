"""Odpowiedniki funkcji ta.* z Pine Script (None = na)."""
import math


def sma(x, n):
    out = [None] * len(x)
    for i in range(n - 1, len(x)):
        w = x[i - n + 1:i + 1]
        if None in w:
            continue
        out[i] = sum(w) / n
    return out


def stdev(x, n):
    """ta.stdev - odchylenie populacyjne (biased=true), jak w Pine."""
    out = [None] * len(x)
    for i in range(n - 1, len(x)):
        w = x[i - n + 1:i + 1]
        if None in w:
            continue
        m = sum(w) / n
        out[i] = math.sqrt(sum((v - m) ** 2 for v in w) / n)
    return out


def ema(x, n):
    """ta.ema - start od SMA z n pierwszych wartosci, potem rekurencja."""
    out = [None] * len(x)
    a = 2.0 / (n + 1)
    prev = None
    for i, v in enumerate(x):
        if v is None:
            continue
        if prev is None:
            if i >= n - 1 and None not in x[i - n + 1:i + 1]:
                prev = sum(x[i - n + 1:i + 1]) / n
                out[i] = prev
        else:
            prev = a * v + (1 - a) * prev
            out[i] = prev
    return out


def shift(x, n):
    """x[n] z Pine (wartosc sprzed n swiec)."""
    return [None] * n + x[:len(x) - n] if n > 0 else list(x)


def mom(x, n):
    s = shift(x, n)
    return [None if a is None or b is None else a - b for a, b in zip(x, s)]


def ffill_onto(cal, pairs):
    """request.security bez lookahead: ostatnia znana wartosc na dzien <= d."""
    out, j, last = [], 0, None
    for d in cal:
        while j < len(pairs) and pairs[j][0] <= d:
            last = pairs[j][1]
            j += 1
        out.append(last)
    return out


def sub(a, b):
    return [None if x is None or y is None else x - y for x, y in zip(a, b)]
