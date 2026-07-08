import asyncio
import os
from dotenv import load_dotenv
import logging

from modules.data_pipeline import DataPipeline
from modules.sentiment_engine import SentimentEngine
from modules.logic_engine import LogicEngine
from modules.notifier import TelegramNotifier
from aiohttp import web

# Dummy server to keep the bot alive on free cloud platforms (Render/Koyeb)
async def health_check(request):
    return web.Response(text="Trading Bot is Live and Monitoring!")

async def start_dummy_server():
    app = web.Application()
    app.router.add_get('/', health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.environ.get("PORT", 8080))
    site = web.TCPSite(runner, '0.0.0.0', port)
    await site.start()
    logging.info(f"Keep-alive web server running on port {port}")

load_dotenv()
logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

# Configuration
# Yahoo Finance uses '^NSEI' for Nifty50, '^NSEBANK' for BankNifty.
# Indian stocks require the '.NS' suffix (National Stock Exchange).
SYMBOLS_TO_TRACK = ['^NSEI', '^NSEBANK', 'RELIANCE.NS', 'HDFCBANK.NS']

async def evaluate_market_loop(pipeline, sentiment, logic, notifier):
    """
    Main loop that periodically evaluates the latest market data and sentiment.
    """
    await asyncio.sleep(6) # Wait for initial data buffer to fill
    
    while True:
        try:
            for symbol in SYMBOLS_TO_TRACK:
                df = pipeline.get_latest_data(symbol)
                
                # We need enough data to evaluate indicators (e.g., 14 for RSI)
                if len(df) < 14:
                    continue
                
                # Fetch sentiment asynchronously
                sent = await sentiment.analyze_symbol(symbol)
                
                # Generate signal
                signal = logic.generate_signal(symbol, df, sent)
                
                if signal:
                    await notifier.broadcast_signal(signal)
            
        except Exception as e:
            logging.error(f"Error in evaluation loop: {e}")
            
        await asyncio.sleep(60) # Evaluate every 60 seconds (matching yfinance 1m candles)

async def main():
    logging.info("Starting Quantitative Trading Signal Generator (Indian Market)...")
    
    # Initialize Modules
    pipeline = DataPipeline(symbols=SYMBOLS_TO_TRACK)
    sentiment = SentimentEngine()
    logic = LogicEngine()
    notifier = TelegramNotifier(
        token=os.getenv('TELEGRAM_BOT_TOKEN')
    )
    
    # Run pipeline stream, telegram listener, web server, and evaluation loop concurrently
    stream_task = asyncio.create_task(pipeline.connect_and_stream())
    telegram_task = asyncio.create_task(notifier.poll_new_users())
    server_task = asyncio.create_task(start_dummy_server())
    eval_task = asyncio.create_task(evaluate_market_loop(pipeline, sentiment, logic, notifier))
    
    await asyncio.gather(stream_task, telegram_task, server_task, eval_task)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("System shutting down.")
