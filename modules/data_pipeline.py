import asyncio
import pandas as pd
import yfinance as yf
import logging

class DataPipeline:
    def __init__(self, symbols, intervals=None):
        if intervals is None:
            intervals = ["1m", "5m", "15m", "1h", "1d"]
        self.symbols = symbols
        self.intervals = intervals
        self.market_data = {sym: {} for sym in symbols}
        self.is_running = False

    async def _fetch_yahoo_data(self):
        """
        Polls Yahoo Finance efficiently using chunked requests and pandas resampling to prevent OOM.
        """
        try:
            # Chunk symbols to avoid massive JSON parsing memory spikes
            chunk_size = 20
            chunks = [self.symbols[i:i + chunk_size] for i in range(0, len(self.symbols), chunk_size)]
            
            for chunk in chunks:
                # 5 days is enough for 1h EMA21 (requires ~3.5 trading days)
                data = yf.download(chunk, period="5d", interval="5m", group_by="ticker", progress=False)
                # Pull Daily data for Long-Term Swing calculations (Lightweight: only 40 rows)
                data_1d = yf.download(chunk, period="40d", interval="1d", group_by="ticker", progress=False)
                
                for symbol in chunk:
                    if len(chunk) == 1:
                        df = data.copy()
                        df_daily = data_1d.copy()
                    else:
                        df = data[symbol].copy()
                        df_daily = data_1d[symbol].copy()
                    
                    df = df.dropna()
                    df.columns = [col.lower() for col in df.columns]
                    
                    df_daily = df_daily.dropna()
                    df_daily.columns = [col.lower() for col in df_daily.columns]
                    
                    if not df.empty:
                        # 1. Store base 5m data and prune to 200 rows max to save memory
                        self.market_data[symbol]['5m'] = df.tail(200)
                        
                        # 2. Mathematically resample to 15m (Limits API requests natively)
                        df_15m = df.resample('15min').agg({
                            'open': 'first',
                            'high': 'max',
                            'low': 'min',
                            'close': 'last',
                            'volume': 'sum'
                        }).dropna()
                        self.market_data[symbol]['15m'] = df_15m.tail(100)
                        
                        # 3. Mathematically resample to 1h
                        df_1h = df.resample('1h').agg({
                            'open': 'first',
                            'high': 'max',
                            'low': 'min',
                            'close': 'last',
                            'volume': 'sum'
                        }).dropna()
                        self.market_data[symbol]['1h'] = df_1h.tail(50)
                        
                    if not df_daily.empty:
                        self.market_data[symbol]['1d'] = df_daily.tail(40)
                        
                # Memory Cleanup Command for 512MB Cloud Tiers
                del data
                del data_1d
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
