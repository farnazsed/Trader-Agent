#!/usr/bin/env python3
"""
RSI Mean Reversion Backtest Strategy
Strategy: Buy when RSI < 30 (oversold), Sell when RSI > 70 (overbought)
Timeframe: 1 hour
Pair: BTC/USDT
"""

import json
import sys
from datetime import datetime
from typing import Dict, List, Tuple

# Configuration
SYMBOL = "BTC/USDT"
TIMEFRAME = "1h"
INITIAL_CAPITAL = 10000.0
RSI_PERIOD = 14
RSI_OVERSOLD = 30
RSI_OVERBOUGHT = 70
TAKER_FEE = 0.0005  # 0.05% per trade


def calculate_rsi(prices: List[float], period: int = 14) -> List[float]:
    """Calculate RSI for a list of prices."""
    if len(prices) < period + 1:
        return []
    
    rsi_values = []
    gains = []
    losses = []
    
    # Calculate initial gains and losses
    for i in range(1, period + 1):
        change = prices[i] - prices[i-1]
        gains.append(max(0, change))
        losses.append(max(0, -change))
    
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    
    if avg_loss == 0:
        rsi_values.append(100.0)
    else:
        rs = avg_gain / avg_loss
        rsi_values.append(100 - (100 / (1 + rs)))
    
    # Calculate subsequent RSI values using smoothed averages
    for i in range(period + 1, len(prices)):
        change = prices[i] - prices[i-1]
        gain = max(0, change)
        loss = max(0, -change)
        
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        
        if avg_loss == 0:
            rsi_values.append(100.0)
        else:
            rs = avg_gain / avg_loss
            rsi_values.append(100 - (100 / (1 + rs)))
    
    return rsi_values


def run_backtest(data: List[Dict]) -> Dict:
    """Run the RSI mean reversion backtest."""
    if len(data) < RSI_PERIOD + 2:
        return {"error": "Insufficient data"}
    
    # Extract closing prices
    closes = [candle['close'] for candle in data]
    
    # Calculate RSI
    rsi_values = calculate_rsi(closes, RSI_PERIOD)
    
    # Initialize tracking variables
    capital = INITIAL_CAPITAL
    position = 0.0  # BTC held
    trades = []
    equity_curve = []
    
    # Align RSI with price data (RSI starts later)
    rsi_offset = RSI_PERIOD
    
    for i in range(len(rsi_values)):
        data_idx = i + rsi_offset
        if data_idx >= len(data):
            break
            
        candle = data[data_idx]
        current_rsi = rsi_values[i]
        timestamp = candle['timestamp']
        price = candle['close']
        
        # Record equity at each step
        current_equity = capital + (position * price)
        equity_curve.append({
            'timestamp': timestamp,
            'equity': current_equity,
            'price': price,
            'rsi': current_rsi
        })
        
        # Trading logic
        if position == 0:
            # Buy signal: RSI crosses below oversold threshold
            if current_rsi < RSI_OVERSOLD:
                # Buy with all available capital
                btc_amount = capital * (1 - TAKER_FEE) / price
                position = btc_amount
                capital = 0
                
                trades.append({
                    'type': 'BUY',
                    'timestamp': timestamp,
                    'price': price,
                    'rsi': current_rsi,
                    'amount': btc_amount
                })
        
        elif position > 0:
            # Sell signal: RSI crosses above overbought threshold
            if current_rsi > RSI_OVERBOUGHT:
                # Sell all position
                sale_value = position * price * (1 - TAKER_FEE)
                capital = sale_value
                
                trades.append({
                    'type': 'SELL',
                    'timestamp': timestamp,
                    'price': price,
                    'rsi': current_rsi,
                    'amount': position,
                    'profit': sale_value - (position * price)
                })
                
                position = 0.0
    
    # Close any open position at the end
    final_price = closes[-1]
    if position > 0:
        capital = position * final_price * (1 - TAKER_FEE)
        position = 0.0
    
    final_equity = capital
    
    # Calculate statistics
    total_return = ((final_equity - INITIAL_CAPITAL) / INITIAL_CAPITAL) * 100
    
    # Calculate max drawdown
    peak = INITIAL_CAPITAL
    max_drawdown = 0.0
    for point in equity_curve:
        if point['equity'] > peak:
            peak = point['equity']
        drawdown = (peak - point['equity']) / peak * 100
        if drawdown > max_drawdown:
            max_drawdown = drawdown
    
    # Count winning/losing trades
    winning_trades = sum(1 for t in trades if t.get('profit', 0) > 0)
    losing_trades = sum(1 for t in trades if t.get('profit', 0) <= 0)
    
    return {
        'strategy': 'RSI Mean Reversion',
        'symbol': SYMBOL,
        'timeframe': TIMEFRAME,
        'initial_capital': INITIAL_CAPITAL,
        'final_equity': final_equity,
        'total_return_pct': total_return,
        'max_drawdown_pct': max_drawdown,
        'total_trades': len(trades),
        'winning_trades': winning_trades,
        'losing_trades': losing_trades,
        'trades': trades,
        'start_date': data[0]['timestamp'],
        'end_date': data[-1]['timestamp'],
        'candles_analyzed': len(data),
        'parameters': {
            'rsi_period': RSI_PERIOD,
            'rsi_oversold': RSI_OVERSOLD,
            'rsi_overbought': RSI_OVERBOUGHT
        }
    }


if __name__ == "__main__":
    # Read JSON data from stdin
    input_data = sys.stdin.read()
    
    try:
        data = json.loads(input_data)
        results = run_backtest(data)
        print(json.dumps(results, indent=2))
    except json.JSONDecodeError as e:
        print(json.dumps({"error": f"Invalid JSON input: {str(e)}"}))
        sys.exit(1)
    except Exception as e:
        print(json.dumps({"error": f"Backtest failed: {str(e)}"}))
        sys.exit(1)
