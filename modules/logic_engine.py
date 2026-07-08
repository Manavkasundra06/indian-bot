import pandas as pd
import pandas_ta as ta

class LogicEngine:
    def __init__(self):
        # We increase the threshold since we are adding more conditions
        self.confidence_threshold = 75.0 

    def evaluate_technicals(self, df: pd.DataFrame) -> dict:
        """
        Calculates advanced strategies: RSI, VWAP, MACD, Volume Spikes, and ATR.
        Requires past market data and current momentum to make decisions.
        """
        if len(df) < 35: # Need enough past data for MACD etc.
            return {"bullish_points": 0, "bearish_points": 0, "signals": []}

        # 1. Momentum & Past Data (RSI & MACD)
        df.ta.rsi(length=14, append=True)
        df.ta.macd(fast=12, slow=26, signal=9, append=True)
        
        # 2. Market Trend & Volatility (VWAP & ATR)
        df.ta.vwap(append=True)
        df.ta.atr(length=14, append=True)
        
        # 3. Volume Moving Average (To detect sudden market moment/volume)
        df['VOL_SMA_20'] = df['volume'].rolling(window=20).mean()

        latest = df.iloc[-1]
        previous = df.iloc[-2]
        
        bullish_points = 0
        bearish_points = 0
        signals = []

        # -- STRATEGY 1: MACD Crossover (Momentum of the market) --
        macd_line = latest.get('MACD_12_26_9', 0)
        macd_signal = latest.get('MACDs_12_26_9', 0)
        prev_macd = previous.get('MACD_12_26_9', 0)
        prev_signal = previous.get('MACDs_12_26_9', 0)
        
        if prev_macd < prev_signal and macd_line > macd_signal: # Bullish Cross
            bullish_points += 25
            signals.append("MACD Bullish Crossover")
        elif prev_macd > prev_signal and macd_line < macd_signal: # Bearish Cross
            bearish_points += 25
            signals.append("MACD Bearish Crossover")

        # -- STRATEGY 2: VWAP (Best intraday strategy for institutions) --
        if 'VWAP_D' in latest and 'close' in latest:
            if latest['close'] > latest['VWAP_D']:
                bullish_points += 15
                signals.append(f"Price holding above VWAP")
            elif latest['close'] < latest['VWAP_D']:
                bearish_points += 15
                signals.append(f"Price falling below VWAP")

        # -- STRATEGY 3: Volume Spike (Sudden moment/interest) --
        if latest['volume'] > (latest['VOL_SMA_20'] * 1.5): # 50% above average volume
            if latest['close'] > latest['open']: # Green candle on high volume
                bullish_points += 15
                signals.append("High Volume Buying Spike")
            else: # Red candle on high volume
                bearish_points += 15
                signals.append("High Volume Selling Spike")

        # -- STRATEGY 4: RSI (Historical Overbought/Oversold context) --
        if 'RSI_14' in latest:
            rsi = latest['RSI_14']
            if rsi < 35:
                bullish_points += 15
                signals.append(f"RSI Oversold ({rsi:.1f})")
            elif rsi > 65:
                bearish_points += 15
                signals.append(f"RSI Overbought ({rsi:.1f})")

        return {
            "bullish_points": bullish_points,
            "bearish_points": bearish_points,
            "signals": signals
        }

    def generate_signal(self, symbol: str, df: pd.DataFrame, sentiment: dict) -> dict:
        """
        Combines Technicals (VWAP, MACD, Volume), Past Market Data, and Latest News Sentiment.
        """
        tech_eval = self.evaluate_technicals(df)
        
        # News Sentiment is a massive driver (Up to 30 points)
        sentiment_score = 0
        if sentiment['classification'] == 'BULLISH':
            sentiment_score = 30 * abs(sentiment['score'])
        elif sentiment['classification'] == 'BEARISH':
            sentiment_score = -30 * abs(sentiment['score'])

        total_bullish = tech_eval['bullish_points'] + max(0, sentiment_score)
        total_bearish = tech_eval['bearish_points'] + abs(min(0, sentiment_score))

        composite_confidence = max(total_bullish, total_bearish)
        
        if composite_confidence > self.confidence_threshold:
            action = "BUY / LONG" if total_bullish > total_bearish else "SELL / SHORT"
            basis = tech_eval['signals'] + [f"Latest News: {sentiment['classification']} ({sentiment['headline']})"]
            
            entry_price = latest['close']
            atr = latest.get('ATRr_14', 50.0) # Default if ATR fails

            # Professional 1:2 Risk-Reward Setup based on current Market Volatility (ATR)
            if "BUY" in action:
                stoploss = entry_price - (1.5 * atr)
                target = entry_price + (3.0 * atr)
                equity_suggestion = f"BUY Equity / Futures"
            else:
                stoploss = entry_price + (1.5 * atr)
                target = entry_price - (3.0 * atr)
                equity_suggestion = f"SHORT Equity / Futures"

            # Calculate Hold Date (Maximum Swing limit based on 5m ATR: Next Day)
            from datetime import datetime, timedelta
            hold_date = (datetime.now() + timedelta(days=1)).strftime('%d-%b-%Y')
            
            return {
                "symbol": symbol.replace('.NS', ''),
                "action": action,
                "confidence": composite_confidence,
                "basis": basis,
                "entry": entry_price,
                "target": target,
                "stoploss": stoploss,
                "options_suggestion": equity_suggestion,
                "duration": f"Hold until {hold_date} EOD"
            }
        return None
