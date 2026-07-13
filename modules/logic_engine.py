import pandas as pd
import pandas_ta as ta

class LogicEngine:
    def __init__(self):
        self.confidence_threshold = 80.0 # Lowered to 80 to allow highly-probable institutional setups to trigger natively.

    def evaluate_technicals(self, symbol: str, mtfa_data: dict) -> dict:
        """
        Calculates MTFA Strategies: EMA Trend, Fibonacci Bounces, RSI, VWAP, MACD, Volume Spikes, and ATR.
        Requires past market data and current momentum to make decisions.
        """
        df_5m = mtfa_data.get('5m')
        df_15m = mtfa_data.get('15m')
        df_1h = mtfa_data.get('1h')
        
        # Abort if data hasn't fully streamed yet
        # EMA_21 only requires 21 candles to calculate mathematically. 5m needs 35 for MACD.
        if df_5m is None or len(df_5m) < 35 or df_15m is None or len(df_15m) < 22 or df_1h is None or len(df_1h) < 22:
            return {"bullish_points": 0, "bearish_points": 0, "signals": []}
            
        is_index = symbol.startswith('^')
        bullish_points = 0
        bearish_points = 0
        signals = []

        # -------------------------------------------------------------
        # 1. Macro Trend: 9/21 EMA Cross on 1H and 15m
        # -------------------------------------------------------------
        df_1h.ta.ema(length=9, append=True)
        df_1h.ta.ema(length=21, append=True)
        df_15m.ta.ema(length=9, append=True)
        df_15m.ta.ema(length=21, append=True)
        
        ema9_1h = df_1h.iloc[-1].get('EMA_9', 0)
        ema21_1h = df_1h.iloc[-1].get('EMA_21', 0)
        ema9_15m = df_15m.iloc[-1].get('EMA_9', 0)
        ema21_15m = df_15m.iloc[-1].get('EMA_21', 0)

        mtfa_bullish = ema9_1h > ema21_1h and ema9_15m > ema21_15m
        mtfa_bearish = ema9_1h < ema21_1h and ema9_15m < ema21_15m
        
        if mtfa_bullish:
            bullish_points += 30
            signals.append("MTFA Trend Alignment (Bullish 1H & 15M EMAs)")
        if mtfa_bearish:
            bearish_points += 30
            signals.append("MTFA Trend Alignment (Bearish 1H & 15M EMAs)")

        # -------------------------------------------------------------
        # 2. Fibonacci Retracements on 15m
        # -------------------------------------------------------------
        recent_15m = df_15m.tail(15) # Look back last 15 periods
        swing_high = recent_15m['high'].max()
        swing_low = recent_15m['low'].min()
        diff = swing_high - swing_low
        
        fib_0382 = swing_high - (diff * 0.382)
        fib_05 = swing_high - (diff * 0.5)
        fib_0618 = swing_high - (diff * 0.618)

        # -------------------------------------------------------------
        # 3. Calculate Core TA on 5m for entry limits
        # -------------------------------------------------------------
        df_5m.ta.rsi(length=14, append=True)
        df_5m.ta.macd(fast=12, slow=26, signal=9, append=True)
        df_5m.ta.vwap(append=True)
        df_5m.ta.atr(length=14, append=True)
        df_5m['VOL_SMA_20'] = df_5m['volume'].rolling(window=20).mean()
        
        latest = df_5m.iloc[-1]
        previous = df_5m.iloc[-2]
        current_price = latest['close']
        
        # Test Fibonacci Bounce?
        if diff > 0:
            if fib_0618 <= current_price <= fib_05:
                bullish_points += 20
                signals.append(f"Golden Pocket Fibonacci Bounce (0.5 - 0.618)")
            elif fib_0382 <= current_price <= fib_05:
                bearish_points += 20 # Rejecting upwards pullback
                signals.append(f"Golden Pocket Fibonacci Rejection (0.382 - 0.5)")

        # -------------------------------------------------------------
        # 4. MACD Momentum (5m)
        # -------------------------------------------------------------
        macd_line = latest.get('MACD_12_26_9', 0)
        macd_signal = latest.get('MACDs_12_26_9', 0)
        prev_macd = previous.get('MACD_12_26_9', 0)
        prev_signal = previous.get('MACDs_12_26_9', 0)
        
        if prev_macd < prev_signal and macd_line > macd_signal: 
            bullish_points += 40 if is_index else 25 
            signals.append("MACD Bullish Crossover (5m)")
        elif prev_macd > prev_signal and macd_line < macd_signal: 
            bearish_points += 40 if is_index else 25
            signals.append("MACD Bearish Crossover (5m)")

        # -------------------------------------------------------------
        # 5. VWAP & Volume (5m Stocks)
        # -------------------------------------------------------------
        if not is_index:
            if 'VWAP_D' in latest and latest['close'] > latest['VWAP_D']:
                bullish_points += 15
                signals.append("Price above VWAP")
            elif 'VWAP_D' in latest and latest['close'] < latest['VWAP_D']:
                bearish_points += 15
                signals.append("Price below VWAP")
                
            if latest['volume'] > (latest['VOL_SMA_20'] * 1.5):
                if latest['close'] > latest['open']:
                    bullish_points += 15
                    signals.append("High Volume Buying Spike")
                else: 
                    bearish_points += 15
                    signals.append("High Volume Selling Spike")

        # -------------------------------------------------------------
        # 6. RSI Momentum (5m)
        # -------------------------------------------------------------
        if 'RSI_14' in latest:
            rsi = latest['RSI_14']
            if rsi > 55:
                bullish_points += 30 if is_index else 15
                signals.append(f"RSI Bullish Momentum ({rsi:.1f})")
            elif rsi < 45:
                bearish_points += 30 if is_index else 15
                signals.append(f"RSI Bearish Momentum ({rsi:.1f})")

        # -------------------------------------------------------------
        # 7. Native Candlestick Pattern Extraction (No TA-Lib needed)
        # -------------------------------------------------------------
        bullish_patterns = []
        bearish_patterns = []
        
        c_open, c_high, c_low, c_close = latest['open'], latest['high'], latest['low'], latest['close']
        p_open, p_high, p_low, p_close = previous['open'], previous['high'], previous['low'], previous['close']

        # Engulfing Analysis
        if p_close < p_open and c_close > c_open and c_close >= p_open and c_open <= p_close:
            bullish_patterns.append("Engulfing")
        elif p_close > p_open and c_close < c_open and c_close <= p_open and c_open >= p_close:
            bearish_patterns.append("Engulfing")
            
        # Hammer / Shooting Star Analysis
        body = abs(c_close - c_open)
        lower_wick = c_open - c_low if c_close > c_open else c_close - c_low
        upper_wick = c_high - c_close if c_close > c_open else c_high - c_open
        
        # Prevent division by zero if body is 0 (Doji)
        if body > 0:
            if lower_wick > (2 * body) and upper_wick < (0.5 * body):
                bullish_patterns.append("Hammer")
            elif upper_wick > (2 * body) and lower_wick < (0.5 * body):
                bearish_patterns.append("ShootingStar")
            
        if bullish_patterns:
            bullish_points += 15
            signals.append(f"Bullish Candlestick(s): {', '.join(bullish_patterns)}")
        if bearish_patterns:
            bearish_points += 15
            signals.append(f"Bearish Candlestick(s): {', '.join(bearish_patterns)}")

        return {
            "bullish_points": bullish_points,
            "bearish_points": bearish_points,
            "signals": signals
        }

    def generate_signal(self, symbol: str, mtfa_data: dict, sentiment: dict) -> dict:
        """
        Combines MTFA Technicals, EMAs, Fibonaccis, and Latest News Sentiment.
        """
        tech_eval = self.evaluate_technicals(symbol, mtfa_data)
        
        # Smart Sentiment: Heavy weighting only if the stock is specifically mentioned!
        sentiment_score = 0
        stock_name = symbol.replace('.NS', '')
        if stock_name.upper() in sentiment['headline'].upper():
            if sentiment['classification'] == 'BULLISH':
                sentiment_score = 30 * abs(sentiment['score'])
            elif sentiment['classification'] == 'BEARISH':
                sentiment_score = -30 * abs(sentiment['score'])
        else:
            # It is just general market news, apply a tiny weight
            if sentiment['classification'] == 'BULLISH':
                sentiment_score = 5 * abs(sentiment['score'])
            elif sentiment['classification'] == 'BEARISH':
                sentiment_score = -5 * abs(sentiment['score'])

        total_bullish = tech_eval['bullish_points'] + max(0, sentiment_score)
        total_bearish = tech_eval['bearish_points'] + abs(min(0, sentiment_score))

        composite_confidence = max(total_bullish, total_bearish)
        
        if composite_confidence > self.confidence_threshold:
            latest = mtfa_data['5m'].iloc[-1]
            action = "BUY / LONG" if total_bullish > total_bearish else "SELL / SHORT"
            basis = tech_eval['signals'] + [f"Latest News: {sentiment['classification']} ({sentiment['headline']})"]
            
            entry_price = latest['close']
            atr = latest.get('ATRr_14', 50.0) # Used for TSL math

            # Professional 1:2 Risk-Reward Setup based on current Market Volatility (ATR)
            if "BUY" in action:
                stoploss = entry_price - (1.5 * atr)
                target = entry_price + (3.0 * atr)
                equity_suggestion = "BUY Equity / Futures"
            else:
                stoploss = entry_price + (1.5 * atr)
                target = entry_price - (3.0 * atr)
                equity_suggestion = "SHORT Equity / Futures"

            # Dynamic Expiry Checking to mathematically avoid Zero-DTE Theta Decay!
            from datetime import datetime, timedelta
            import pytz
            ist = pytz.timezone('Asia/Kolkata')
            day_of_week = datetime.now(ist).weekday()
            
            expiry_str = "[Nearest Expiry]"
            if "^NSEBANK" in symbol and day_of_week == 2:
                expiry_str = "[NEXT WEEK Expiry] (Avoid Theta Decay!)"
            elif "^NSEI" in symbol and day_of_week == 3:
                expiry_str = "[NEXT WEEK Expiry] (Avoid Theta Decay!)"
            elif "^BSESN" in symbol and day_of_week == 4:
                expiry_str = "[NEXT WEEK Expiry] (Avoid Theta Decay!)"

            # F&O Options ITM (In-The-Money) Strike Selection for High Delta
            strike_suggestion = equity_suggestion
            if "^NSEI" in symbol:
                offset = 100 if "BUY" in action else -100
                strike = round((entry_price - offset) / 50) * 50
                opt_type = "CE (Call)" if "BUY" in action else "PE (Put)"
                strike_suggestion = f"NIFTY {strike} {opt_type} {expiry_str}"
            elif "^NSEBANK" in symbol:
                offset = 200 if "BUY" in action else -200
                strike = round((entry_price - offset) / 100) * 100
                opt_type = "CE (Call)" if "BUY" in action else "PE (Put)"
                strike_suggestion = f"BANKNIFTY {strike} {opt_type} {expiry_str}"
            elif "^BSESN" in symbol:
                offset = 200 if "BUY" in action else -200
                strike = round((entry_price - offset) / 100) * 100
                opt_type = "CE (Call)" if "BUY" in action else "PE (Put)"
                strike_suggestion = f"SENSEX {strike} {opt_type} {expiry_str}"
            else: 
                # For Individual Stocks (Nifty 100) that have F&O
                opt_type = "CE (Call)" if "BUY" in action else "PE (Put)"
                strike_suggestion = f"{stock_name} ITM {opt_type} [Nearest Expiry] OR {equity_suggestion}"

            # Calculate Hold Date (Maximum Swing limit based on 5m ATR: Next Day)
            hold_date = (datetime.now(ist) + timedelta(days=1)).strftime('%d-%b-%Y')
            
            return {
                "symbol": stock_name,
                "action": action,
                "confidence": composite_confidence,
                "basis": basis,
                "entry": entry_price,
                "target": target,
                "stoploss": stoploss,
                "atr": atr, # Secretly passed to the main loop for Trailing Stoploss math
                "options_suggestion": strike_suggestion,
                "duration": f"Hold until {hold_date} EOD"
            }
        return None
