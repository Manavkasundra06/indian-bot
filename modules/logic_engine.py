import pandas as pd
import pandas_ta as ta

class LogicEngine:
    def __init__(self):
        self.confidence_threshold = 80.0 # Lowered to 80 to allow highly-probable institutional setups to trigger natively.

    def update_threshold_from_vix(self, vix_data):
        if vix_data is None or '5m' not in vix_data or vix_data['5m'].empty:
            self.confidence_threshold = 80.0
            return
            
        latest_vix = vix_data['5m'].iloc[-1]['close']
        if latest_vix < 12.0:
            self.confidence_threshold = 90.0 # Low vol, fakeouts common
        elif latest_vix > 18.0:
            self.confidence_threshold = 75.0 # High vol, trends run deep
        else:
            self.confidence_threshold = 80.0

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
            
        # MACRO REGIME FILTER (200 EMA on 5m)
        df_5m.ta.ema(length=200, append=True)
        ema200_5m = df_5m.iloc[-1].get('EMA_200', 0)
        
        if ema200_5m > 0:
            if df_5m.iloc[-1]['close'] < ema200_5m:
                bullish_points = -1000 # Block longs in Bearish regime
            else:
                bearish_points = -1000 # Block shorts in Bullish regime

        # -------------------------------------------------------------
        # 2. Dynamic Session Fibonacci Retracements
        # -------------------------------------------------------------
        # Draw Fibs based on the High/Low of the entire available data instead of just 15 periods
        swing_high = df_15m['high'].max()
        swing_low = df_15m['low'].min()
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
        # 4. Volume Profile (Point of Control - POC)
        # -------------------------------------------------------------
        try:
            today_date = latest.name.date()
            df_today = df_5m[df_5m.index.date == today_date].copy()
            if not df_today.empty:
                df_today['price_level'] = df_today['close'].round(0)
                volume_profile = df_today.groupby('price_level')['volume'].sum()
                if not volume_profile.empty:
                    poc = volume_profile.idxmax()
                    # If price is bouncing off POC (within 0.2%)
                    if abs(current_price - poc) / poc < 0.002:
                        if latest['close'] > latest['open']:
                            bullish_points += 40 if is_index else 25
                            signals.append("Bullish POC Bounce")
                        else:
                            bearish_points += 40 if is_index else 25
                            signals.append("Bearish POC Bounce")
        except Exception:
            pass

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

        # Engulfing Analysis (Filtered by ATR Volatility)
        atr_val = latest.get('ATRr_14', c_close * 0.005)
        if body > (0.75 * atr_val):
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

        # -------------------------------------------------------------
        # 8. Institutional Features: FVG, Squeeze, PDH/PDL, Scalping
        # -------------------------------------------------------------
        # A. Previous Day Liquidity Zones (PDH, PDL, PDC)
        today_date = latest.name.date()
        df_prev_days = df_5m[df_5m.index.date < today_date]
        if not df_prev_days.empty:
            prev_day_date = df_prev_days.index.date[-1]
            pdh = df_prev_days[df_prev_days.index.date == prev_day_date]['high'].max()
            pdl = df_prev_days[df_prev_days.index.date == prev_day_date]['low'].min()
            pdc = df_prev_days.iloc[-1]['close']
            
            # Bounce off PDC
            if abs(current_price - pdc) / pdc < 0.002:
                if latest['close'] > latest['open']:
                    bullish_points += 20
                    signals.append("Bouncing off Previous Day Close (Support)")
                else:
                    bearish_points += 20
                    signals.append("Rejecting Previous Day Close (Resistance)")
                    
        # B. Smart Money Concepts: Fair Value Gap (FVG)
        prev2 = df_5m.iloc[-3]
        if latest['low'] > prev2['high']:
            bullish_points += 25
            signals.append("Institutional Bullish Fair Value Gap (FVG) Created")
        elif latest['high'] < prev2['low']:
            bearish_points += 25
            signals.append("Institutional Bearish Fair Value Gap (FVG) Created")
            
        # C. TTM Squeeze (Bollinger Bands vs Keltner Channels)
        df_5m.ta.bbands(length=20, std=2, append=True)
        df_5m.ta.kc(length=20, scalar=1.5, append=True)
        
        bb_upper = latest.get('BBU_20_2.0', 0)
        bb_lower = latest.get('BBL_20_2.0', 0)
        kc_upper = latest.get('KCUe_20_1.5', 0)
        kc_lower = latest.get('KCle_20_1.5', 0)
        
        if bb_upper > 0 and kc_upper > 0:
            if bb_upper < kc_upper and bb_lower > kc_lower:
                signals.append("Volatility Compression (TTM Squeeze ON)")
            else:
                prev_bb_upper = previous.get('BBU_20_2.0', 0)
                prev_kc_upper = previous.get('KCUe_20_1.5', 0)
                if prev_bb_upper < prev_kc_upper:
                    if latest['close'] > latest['open']:
                        bullish_points += 35
                        signals.append("TTM Squeeze Fired LONG!")
                    else:
                        bearish_points += 35
                        signals.append("TTM Squeeze Fired SHORT!")
                        
        # D. Index F&O Scalping (ORB & Inside Bar)
        if is_index:
            # Inside Bar Breakout
            if previous['high'] < prev2['high'] and previous['low'] > prev2['low']:
                if latest['close'] > previous['high']:
                    bullish_points += 40
                    signals.append("Bullish Inside Bar Breakout (Gamma Scalp)")
                elif latest['close'] < previous['low']:
                    bearish_points += 40
                    signals.append("Bearish Inside Bar Breakout (Gamma Scalp)")
            
            # Opening Range Breakout (ORB)
            import datetime as dt
            time_0915 = dt.time(9, 15)
            time_0930 = dt.time(9, 30)
            df_today = df_5m[df_5m.index.date == today_date]
            orb_candles = df_today.between_time(time_0915, time_0930)
            if not orb_candles.empty:
                orb_high = orb_candles['high'].max()
                orb_low = orb_candles['low'].min()
                if previous['close'] < orb_high and latest['close'] > orb_high:
                    bullish_points += 40
                    signals.append("Opening Range Breakout (ORB) - HIGH")
                elif previous['close'] > orb_low and latest['close'] < orb_low:
                    bearish_points += 40
                    signals.append("Opening Range Breakout (ORB) - LOW")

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
            is_index = symbol.startswith('^')
            
            # Suppress SELL / SHORT signals for individual stocks (Investment Only)
            if not is_index and "SELL" in action:
                return None
                
            basis = tech_eval['signals'] + [f"Latest News: {sentiment['classification']} ({sentiment['headline']})"]
            
            entry_price = latest['close']
            atr = latest.get('ATRr_14', entry_price * 0.005) # Dynamic Fallback: 0.5% of price if ATR missing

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
            now_ist = datetime.now(ist)
            day_of_week = now_ist.weekday()
            hour = now_ist.hour
            
            # T-1 Rollover logic: Roll over to next week if it's expiry day, or if it's after 14:00 on the day before expiry.
            expiry_str = "[Nearest Expiry]"
            if "^NSEBANK" in symbol and (day_of_week == 2 or (day_of_week == 1 and hour >= 14)):
                expiry_str = "[NEXT WEEK Expiry] (Avoid Theta Decay!)"
            elif "^NSEI" in symbol and (day_of_week == 3 or (day_of_week == 2 and hour >= 14)):
                expiry_str = "[NEXT WEEK Expiry] (Avoid Theta Decay!)"
            elif "^BSESN" in symbol and (day_of_week == 4 or (day_of_week == 3 and hour >= 14)):
                expiry_str = "[NEXT WEEK Expiry] (Avoid Theta Decay!)"

            # F&O Options ITM (In-The-Money) Strike Selection for Indices
            # Stocks are strictly for Equity Investment.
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
                # For Individual Stocks (Nifty 100)
                # Professional ATR-based Position Sizing (1% Risk on 1,00,000 INR Capital)
                base_capital = 100000.0
                risk_percent = 0.01
                risk_amount = base_capital * risk_percent
                risk_per_share = abs(entry_price - stoploss)
                
                if risk_per_share > 0:
                    quantity = int(risk_amount / risk_per_share)
                else:
                    quantity = 1
                strike_suggestion = f"BUY {quantity} Shares (1% Risk on ₹1L)"

            # Calculate Entry Zone (0.2 ATR Buffer)
            entry_lower = entry_price - (0.2 * atr)
            entry_upper = entry_price + (0.2 * atr)
            entry_zone = f"{min(entry_lower, entry_upper):.2f} - {max(entry_lower, entry_upper):.2f}"

            # Calculate Hold Date and Time Horizon
            if is_index:
                duration = "Intraday Scalp (15 mins - 3 hours)"
            else:
                df_1d = mtfa_data.get('1d')
                if df_1d is not None and len(df_1d) >= 22:
                    df_1d.ta.ema(length=9, append=True)
                    df_1d.ta.ema(length=21, append=True)
                    ema9 = df_1d.iloc[-1].get('EMA_9', 0)
                    ema21 = df_1d.iloc[-1].get('EMA_21', 0)
                    if (action == "BUY / LONG" and ema9 > ema21) or (action == "SELL / SHORT" and ema9 < ema21):
                        duration = "Macro Swing Trade (1 - 4 Weeks)"
                        # Widen TP for long term swings
                        target = entry_price + (6.0 * atr) if "BUY" in action else entry_price - (6.0 * atr)
                    else:
                        duration = "Short-term Swing Trade (1 - 4 Days)"
                else:
                    duration = "Short-term Swing Trade (1 - 4 Days)"
            
            return {
                "symbol": stock_name,
                "action": action,
                "confidence": composite_confidence,
                "basis": basis,
                "entry": entry_price,
                "entry_zone": entry_zone,
                "target": target,
                "stoploss": stoploss,
                "atr": atr, # Secretly passed to the main loop for Trailing Stoploss math
                "options_suggestion": strike_suggestion,
                "duration": duration
            }
        return None

    def evaluate_active_trade(self, trade: dict, mtfa_data: dict) -> tuple:
        """
        Actively monitors a live trade for structural breaks or massive momentum shifts against the position.
        Returns (True, reason) if an Emergency Exit is required, else (False, None).
        """
        df_5m = mtfa_data.get('5m')
        if df_5m is None or len(df_5m) < 3:
            return False, None
            
        latest = df_5m.iloc[-1]
        prev2 = df_5m.iloc[-3]
        action = trade['action']
        
        df_5m.ta.ema(length=200, append=True)
        ema200 = df_5m.iloc[-1].get('EMA_200', 0)
        
        if "BUY" in action:
            # Emergency Exit 1: Massive Bearish FVG forms against us
            if latest['high'] < prev2['low']:
                return True, "Institutional Bearish Gap (FVG) formed against Long position!"
            # Emergency Exit 2: Price breaks deeply below 200 EMA
            if ema200 > 0 and latest['close'] < (ema200 * 0.998):
                return True, "Macro Trend Broken: Price collapsed below 5m 200 EMA!"
        else:
            # Emergency Exit 1: Massive Bullish FVG forms against us
            if latest['low'] > prev2['high']:
                return True, "Institutional Bullish Gap (FVG) formed against Short position!"
            # Emergency Exit 2: Price breaks deeply above 200 EMA
            if ema200 > 0 and latest['close'] > (ema200 * 1.002):
                return True, "Macro Trend Broken: Price exploded above 5m 200 EMA!"
                
        return False, None

    def generate_eod_report(self, market_data_dict: dict) -> dict:
        """
        Scans all daily charts to provide Support/Resistance for Indices
        and finding the top watchlist stocks for the next day.
        """
        report = {
            "indices": [],
            "watchlist": []
        }
        
        for symbol, mtfa_data in market_data_dict.items():
            df_1d = mtfa_data.get('1d')
            if df_1d is None or len(df_1d) < 22:
                continue
                
            latest = df_1d.iloc[-1]
            previous = df_1d.iloc[-2]
            prev2 = df_1d.iloc[-3]
            
            is_index = symbol.startswith('^')
            
            # 1. Index S/R Mapping
            if is_index:
                recent_high = df_1d['high'].tail(5).max()
                recent_low = df_1d['low'].tail(5).min()
                
                df_1d.ta.ema(length=21, append=True)
                ema21 = latest.get('EMA_21', latest['close'])
                bias = "Bullish" if latest['close'] > ema21 else "Bearish"
                
                report["indices"].append({
                    "symbol": symbol.replace('^', ''),
                    "close": latest['close'],
                    "support": recent_low,
                    "resistance": recent_high,
                    "bias": bias
                })
            else:
                # 2. Stock Watchlist Scanning
                setup = None
                
                # A. Daily Inside Bar
                if previous['high'] < prev2['high'] and previous['low'] > prev2['low']:
                    if latest['high'] < previous['high'] and latest['low'] > previous['low']:
                        setup = "Double Inside Bar (Massive Compression)"
                    else:
                        setup = "Daily Inside Bar"
                
                # B. Daily TTM Squeeze
                df_1d.ta.bbands(length=20, std=2, append=True)
                df_1d.ta.kc(length=20, scalar=1.5, append=True)
                bb_upper = latest.get('BBU_20_2.0', 0)
                kc_upper = latest.get('KCUe_20_1.5', 0)
                bb_lower = latest.get('BBL_20_2.0', 0)
                kc_lower = latest.get('KCle_20_1.5', 0)
                
                if bb_upper > 0 and kc_upper > 0 and bb_upper < kc_upper and bb_lower > kc_lower:
                    if not setup: setup = "TTM Volatility Squeeze"
                    else: setup += " + TTM Squeeze"
                
                if setup:
                    report["watchlist"].append({
                        "symbol": symbol.replace('.NS', ''),
                        "setup": setup,
                        "close": latest['close']
                    })
                    
        return report
