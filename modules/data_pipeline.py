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
        Polls Yahoo Finance for MTFA Intervals.
        """
        try:
            # We fetch different periods for different intervals to minimize data payload
            periods = {"1m": "2d", "5m": "5d", "15m": "1mo", "1h": "1mo"}
            for interval in self.intervals:
                # yfinance allows bulk downloading, which saves API requests.
                data = yf.download(self.symbols, period=periods[interval], interval=interval, group_by="ticker", progress=False)
                
                for symbol in self.symbols:
                    if len(self.symbols) == 1:
                        df = data.copy()
                    else:
                        df = data[symbol].copy()
                    
                    df = df.dropna()
                    df.reset_index(inplace=True)
                    df.columns = [col.lower() for col in df.columns]
                    
                    if not df.empty:
                        self.market_data[symbol][interval] = df
                        
        except Exception as e:
            logging.error(f"[DATA] Failed to fetch MTFA from Yahoo Finance: {e}")

    async def connect_and_stream(self):
        """
        Since yfinance is a REST API and not a WebSocket, we simulate a stream
        by polling the API every 60 seconds (to capture the 1m candle).
        """
        self.is_running = True
        logging.info(f"[DATA] Started Polling MTFA for: {len(self.symbols)} symbols")
        
        while self.is_running:
            await self._fetch_yahoo_data()
            await asyncio.sleep(60)

    def get_latest_data(self, symbol) -> dict:
        """
        Returns the MTFA dict: {'1m': df, '5m': df, ...}
        """
        return self.market_data.get(symbol, {})
