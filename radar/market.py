"""Prices and options via yfinance (Yahoo data, for personal use only).

Implied move = (call + put at the strike nearest the price) ÷ price,
using the first option expiry AFTER the event date.
"""
import math

import yfinance as yf


def _mid(row) -> float | None:
    bid, ask, last = row.get("bid"), row.get("ask"), row.get("lastPrice")
    if bid and ask and bid > 0 and ask > 0:
        return (bid + ask) / 2
    if last and last > 0:
        return float(last)
    return None


def quote(ticker: str) -> dict | None:
    t = yf.Ticker(ticker)
    h = t.history(period="1mo").dropna(subset=["Close"])   # ignore the empty row of the current day
    if h.empty:
        return None
    fi = t.fast_info

    def safe(attr):
        try:
            v = getattr(fi, attr)
            return float(v) if v is not None and not math.isnan(v) else None
        except Exception:
            return None
    return {
        "price": float(h["Close"].iloc[-1]),
        "day": h.index[-1].date().isoformat(),
        "market_cap": safe("market_cap"),
        "avg_volume": float(h["Volume"].mean()),
    }


def implied_move(ticker: str, event_date: str, price: float) -> dict | None:
    t = yf.Ticker(ticker)
    try:
        expiries = [v for v in t.options if v >= event_date]
    except Exception:
        return None
    if not expiries:
        return None
    expiry = expiries[0]
    chain = t.option_chain(expiry)
    calls, puts = chain.calls, chain.puts
    if calls.empty or puts.empty:
        return None
    common = sorted(set(calls["strike"]) & set(puts["strike"]), key=lambda s: abs(s - price))
    for strike in common[:3]:  # nearest strike with usable prices
        c = _mid(calls[calls["strike"] == strike].iloc[0])
        p = _mid(puts[puts["strike"] == strike].iloc[0])
        if c and p:
            straddle = c + p
            return {"expiry": expiry, "strike": float(strike), "straddle": straddle,
                    "price": price, "implied_pct": round(straddle / price * 100, 1)}
    return None


def history(ticker: str, period: str = "1y") -> list[dict]:
    """Daily closes and volume for the chart."""
    h = yf.Ticker(ticker).history(period=period)
    return [{"day": i.date().isoformat(), "close": round(float(c), 4), "volume": float(v)}
            for i, c, v in zip(h.index, h["Close"], h["Volume"]) if not math.isnan(c)]


def positioning(ticker: str, event_date: str | None = None) -> dict:
    """How the market is positioned: short interest, analysts and options (calls = bets on rising,
    puts = bets on falling prices) for the first expiry after the event."""
    t = yf.Ticker(ticker)
    try:
        info = t.info or {}
    except Exception:
        info = {}

    def num(k):
        v = info.get(k)
        return float(v) if isinstance(v, (int, float)) and not math.isnan(v) else None
    out = {
        "short_pct_float": round(num("shortPercentOfFloat") * 100, 1) if num("shortPercentOfFloat") is not None else None,
        "short_ratio": num("shortRatio"),
        "analyst_count": num("numberOfAnalystOpinions"),
        "analyst_rating": num("recommendationMean"),      # 1 = strong buy … 5 = sell
        "target_mean": num("targetMeanPrice"),
        "target_high": num("targetHighPrice"),
        "target_low": num("targetLowPrice"),
        "high_52w": num("fiftyTwoWeekHigh"),
        "low_52w": num("fiftyTwoWeekLow"),
        "calls_oi": None, "puts_oi": None, "calls_vol": None, "puts_vol": None, "expiry": None,
    }
    if event_date:
        try:
            expiries = [v for v in t.options if v >= event_date]
            if expiries:
                c = t.option_chain(expiries[0])
                out.update({
                    "expiry": expiries[0],
                    "calls_oi": float(c.calls["openInterest"].fillna(0).sum()),
                    "puts_oi": float(c.puts["openInterest"].fillna(0).sum()),
                    "calls_vol": float(c.calls["volume"].fillna(0).sum()),
                    "puts_vol": float(c.puts["volume"].fillna(0).sum()),
                })
        except Exception:
            pass
    return out
