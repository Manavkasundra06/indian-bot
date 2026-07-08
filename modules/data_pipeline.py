import asyncio
import pandas as pd
import yfinance as yf
import logging

class DataPipeline:
    def __init__(self, symbols, interval="1m"):
        self.symbols = symbols
        self.interval = interval
        self.market_data = {}
        self.is_running = False

    async def _fetch_yahoo_data(self):
        """
        Polls Yahoo Finance for the latest 1-minute candle data for all symbols.
        """
        try:
            # yfinance allows bulk downloading, which saves API requests.
            # We fetch 1 day of data at the 1-minute interval.
            data = yf.download(self.symbols, period="2d", interval=self.interval, group_by="ticker", progress=False)
            
            for symbol in self.symbols:
                # Extract the dataframe for the specific symbol
                if len(self.symbols) == 1:
                    df = data.copy()
                else:
                    df = data[symbol].copy()
                
                # Cleanup and standardize column names for the LogicEngine
                df = df.dropna()
                df.reset_index(inplace=True)
                # Rename columns from yf's capitalized names to lowercase, accommodating Datetime/Date
                df.columns = [col.lower() for col in df.columns]
                
                if not df.empty:
                    self.market_data[symbol] = df
                    
        except Exception as e:
            logging.error(f"[DATA] Failed to fetch layout from Yahoo Finance: {e}")

    async def connect_and_stream(self):
        """
        Since yfinance is a REST API and not a WebSocket, we simulate a stream
        by polling the API every 60 seconds (to avoid rate limits).
        """
        self.is_running = True
        logging.info(f"[DATA] Started Polling yfinance for: {self.symbols}")
        
        while self.is_running:
            await self._fetch_yahoo_data()
            # Wait 60 seconds before fetching the next 1-minute candle
            await asyncio.sleep(60)

    def get_latest_data(self, symbol) -> pd.DataFrame:
        """
        Returns the latest aggregated dataframe for the logic engine.
        """
        return self.market_data.get(symbol, pd.DataFrame())
