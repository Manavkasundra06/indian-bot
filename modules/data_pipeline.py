import asyncio
import pandas as pd
import yfinance as yf
import logging

class DataPipeline:
    def __init__(self, symbols, intervals=None):
        if intervals is None:
            intervals = ["1m", "5m", "15m", "1h"]
        self.symbols = symbols
        self.intervals = intervals
        self.market_data = {sym: {} for sym in symbols}
        self.is_running = False

    async def _fetch_yahoo_data(self):
        """
        Polls Yahoo Finance efficiently using pandas resampling to avoid rate limits.
        """
        try:
            # We ONLY pull 5m data for exactly 7 days to guarantee enough macro bars for EMA21 (4.9 trading days).
            # This fundamentally halves the RAM payload compared to old versions while preserving math.
            data = yf.download(self.symbols, period="7d", interval="5m", group_by="ticker", progress=False)
            
            for symbol in self.symbols:
                if len(self.symbols) == 1:
                    df = data.copy()
                else:
                    df = data[symbol].copy()
                
                df = df.dropna()
                df.columns = [col.lower() for col in df.columns]
                
                if not df.empty:
                    # 1. Store base 5m data
                    self.market_data[symbol]['5m'] = df
                    
                    # 2. Mathematically resample to 15m (Limits API requests natively)
                    df_15m = df.resample('15min').agg({
                        'open': 'first',
                        'high': 'max',
                        'low': 'min',
                        'close': 'last',
                        'volume': 'sum'
                    }).dropna()
                    self.market_data[symbol]['15m'] = df_15m
                    
                    # 3. Mathematically resample to 1h
                    df_1h = df.resample('1h').agg({
                        'open': 'first',
                        'high': 'max',
                        'low': 'min',
                        'close': 'last',
                        'volume': 'sum'
                    }).dropna()
                    self.market_data[symbol]['1h'] = df_1h
                    
            # Memory Cleanup Command for 512MB Cloud Tiers
            del data
            import gc
            gc.collect()
                        
        except Exception as e:
            logging.error(f"[DATA] Failed to fetch data from Yahoo Finance: {e}")

    async def connect_and_stream(self):
        self.is_running = True
        logging.info(f"[DATA] Started Polling MTFA for: {len(self.symbols)} symbols")
        
        while self.is_running:
            await self._fetch_yahoo_data()
            await asyncio.sleep(60)

    def get_latest_data(self, symbol) -> dict:
        return self.market_data.get(symbol, {})
