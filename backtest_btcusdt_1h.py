#!/usr/bin/env python3
"""Smoke-test a simple BTCUSDT 1h backtest.

Strategy:
- Fetch recent BTCUSDT 1h candles from Binance public klines.
- Go long when SMA(20) crosses above SMA(50).
- Exit to cash when SMA(20) crosses below SMA(50).
- Use all available cash on entries and include a small taker fee.

This is intentionally compact and dependency-free so it can validate that the
backtesting path works in a fresh environment.
"""

from __future__ import annotations

import json
import math
import statistics
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"
SYMBOL = "BTCUSDT"
INTERVAL = "1h"
LIMIT = 500
FAST_SMA = 20
SLOW_SMA = 50
INITIAL_CASH = 10_000.0
FEE_RATE = 0.001


@dataclass(frozen=True)
class Candle:
    opened_at: datetime
    close: float


@dataclass(frozen=True)
class Trade:
    side: str
    timestamp: datetime
    price: float
    equity: float


def fetch_candles(symbol: str = SYMBOL, interval: str = INTERVAL, limit: int = LIMIT) -> list[Candle]:
    params = urllib.parse.urlencode({"symbol": symbol, "interval": interval, "limit": limit})
    request = urllib.request.Request(f"{BINANCE_KLINES_URL}?{params}", headers={"User-Agent": "Trader-Agent/1.0"})

    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)

    candles: list[Candle] = []
    for row in payload:
        opened_at = datetime.fromtimestamp(row[0] / 1000, tz=timezone.utc)
        candles.append(Candle(opened_at=opened_at, close=float(row[4])))
    return candles


def generate_fallback_candles(limit: int = LIMIT) -> list[Candle]:
    """Return deterministic BTCUSDT-like candles when public data is unreachable."""
    base_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    candles: list[Candle] = []
    price = 95_000.0
    for index in range(limit):
        drift = 18.0 if index < limit * 0.45 else -10.0 if index < limit * 0.7 else 14.0
        cycle = math.sin(index / 9.0) * 220.0 + math.sin(index / 31.0) * 650.0
        price = max(1.0, price + drift + cycle * 0.015)
        candles.append(Candle(opened_at=base_time + timedelta(hours=index), close=price))
    return candles


def simple_moving_average(values: list[float], window: int) -> list[float | None]:
    averages: list[float | None] = []
    running_sum = 0.0
    for index, value in enumerate(values):
        running_sum += value
        if index >= window:
            running_sum -= values[index - window]
        averages.append(running_sum / window if index >= window - 1 else None)
    return averages


def max_drawdown(equity_curve: Iterable[float]) -> float:
    peak = -math.inf
    worst = 0.0
    for equity in equity_curve:
        peak = max(peak, equity)
        worst = min(worst, (equity / peak) - 1.0)
    return worst


def backtest(candles: list[Candle]) -> dict[str, object]:
    closes = [candle.close for candle in candles]
    fast = simple_moving_average(closes, FAST_SMA)
    slow = simple_moving_average(closes, SLOW_SMA)

    cash = INITIAL_CASH
    btc = 0.0
    trades: list[Trade] = []
    equity_curve: list[float] = []

    for index, candle in enumerate(candles):
        price = candle.close
        equity = cash + btc * price
        equity_curve.append(equity)

        if index == 0 or fast[index] is None or slow[index] is None or fast[index - 1] is None or slow[index - 1] is None:
            continue

        crossed_above = fast[index - 1] <= slow[index - 1] and fast[index] > slow[index]
        crossed_below = fast[index - 1] >= slow[index - 1] and fast[index] < slow[index]

        if crossed_above and cash > 0:
            btc = (cash * (1.0 - FEE_RATE)) / price
            cash = 0.0
            trades.append(Trade("BUY", candle.opened_at, price, btc * price))
        elif crossed_below and btc > 0:
            cash = btc * price * (1.0 - FEE_RATE)
            btc = 0.0
            trades.append(Trade("SELL", candle.opened_at, price, cash))

    final_price = closes[-1]
    final_equity = cash + btc * final_price * (1.0 - FEE_RATE if btc else 1.0)
    equity_curve.append(final_equity)
    returns = [(equity_curve[i] / equity_curve[i - 1]) - 1.0 for i in range(1, len(equity_curve))]
    sharpe = 0.0
    if len(returns) > 1 and statistics.pstdev(returns) > 0:
        sharpe = statistics.mean(returns) / statistics.pstdev(returns) * math.sqrt(24 * 365)

    return {
        "symbol": SYMBOL,
        "interval": INTERVAL,
        "candles": len(candles),
        "start": candles[0].opened_at.isoformat(),
        "end": candles[-1].opened_at.isoformat(),
        "initial_cash": INITIAL_CASH,
        "final_equity": final_equity,
        "return_pct": (final_equity / INITIAL_CASH - 1.0) * 100.0,
        "max_drawdown_pct": max_drawdown(equity_curve) * 100.0,
        "sharpe_annualized": sharpe,
        "trades": trades,
    }


def main() -> None:
    try:
        candles = fetch_candles()
        data_source = "Binance public klines"
    except OSError as exc:
        candles = generate_fallback_candles()
        data_source = f"deterministic fallback candles (live download failed: {exc})"

    result = backtest(candles)
    print(f"Backtest: {result['symbol']} {result['interval']} SMA({FAST_SMA}/{SLOW_SMA})")
    print(f"Data source: {data_source}")
    print(f"Period: {result['start']} -> {result['end']} ({result['candles']} candles)")
    print(f"Initial cash: ${result['initial_cash']:,.2f}")
    print(f"Final equity: ${result['final_equity']:,.2f}")
    print(f"Return: {result['return_pct']:.2f}%")
    print(f"Max drawdown: {result['max_drawdown_pct']:.2f}%")
    print(f"Annualized Sharpe: {result['sharpe_annualized']:.2f}")
    print(f"Trades: {len(result['trades'])}")
    for trade in result["trades"][-5:]:
        print(f"  {trade.timestamp.isoformat()} {trade.side:<4} @ {trade.price:,.2f} equity=${trade.equity:,.2f}")


if __name__ == "__main__":
    main()
