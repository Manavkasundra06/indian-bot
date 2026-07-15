import asyncio
import os
from dotenv import load_dotenv
import logging

from modules.data_pipeline import DataPipeline
from modules.sentiment_engine import SentimentEngine
from modules.logic_engine import LogicEngine
from modules.notifier import TelegramNotifier
from aiohttp import web
import pytz
from datetime import datetime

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
# Tracking the Major Indices (F&O) and the Entire NIFTY 100 Basket
SYMBOLS_TO_TRACK = [
    # Top Indices
    '^NSEI', '^NSEBANK', '^BSESN', '^INDIAVIX',
    # NIFTY 50
    'ADANIENT.NS', 'ADANIPORTS.NS', 'APOLLOHOSP.NS', 'ASIANPAINT.NS', 'AXISBANK.NS',
    'BAJAJ-AUTO.NS', 'BAJFINANCE.NS', 'BAJAJFINSV.NS', 'BPCL.NS', 'BHARTIARTL.NS',
    'BRITANNIA.NS', 'CIPLA.NS', 'COALINDIA.NS', 'DIVISLAB.NS', 'DRREDDY.NS',
    'EICHERMOT.NS', 'GRASIM.NS', 'HCLTECH.NS', 'HDFCBANK.NS', 'HDFCLIFE.NS',
    'HEROMOTOCO.NS', 'HINDALCO.NS', 'HINDUNILVR.NS', 'ICICIBANK.NS', 'ITC.NS',
    'INDUSINDBK.NS', 'INFY.NS', 'JSWSTEEL.NS', 'KOTAKBANK.NS', 'LTIM.NS',
    'LT.NS', 'M&M.NS', 'MARUTI.NS', 'NTPC.NS', 'NESTLEIND.NS',
    'ONGC.NS', 'POWERGRID.NS', 'RELIANCE.NS', 'SBILIFE.NS', 'SBIN.NS',
    'SUNPHARMA.NS', 'TCS.NS', 'TATACONSUM.NS', 'TATAMOTORS.NS', 'TATASTEEL.NS',
    'TECHM.NS', 'TITAN.NS', 'UPL.NS', 'ULTRACEMCO.NS', 'WIPRO.NS',
    # NIFTY NEXT 50 (Midcap Favorites)
    'ABB.NS', 'ADANIENSOL.NS', 'ADANIGREEN.NS', 'AWL.NS', 'ATGL.NS',
    'AMBUJACEM.NS', 'DMART.NS', 'BAJAJHLDNG.NS', 'BANKBARODA.NS', 'BEL.NS',
    'BOSCHLTD.NS', 'CANBK.NS', 'CHOLAFIN.NS', 'COLPAL.NS', 'DLF.NS',
    'DABUR.NS', 'GAIL.NS', 'GODREJCP.NS', 'HAVELLS.NS', 'HAL.NS',
    'HINDZINC.NS', 'ICICIGI.NS', 'ICICIPRULI.NS', 'IOC.NS', 'IRCTC.NS',
    'IRFC.NS', 'INDIGO.NS', 'JIOFIN.NS', 'JINDALSTEL.NS', 'KALYANKJIL.NS',
    'LICI.NS', 'MARICO.NS', 'MUTHOOTFIN.NS', 'NAUKRI.NS', 'PIIND.NS',
    'PIDILITIND.NS', 'POLYCAB.NS', 'PFC.NS', 'RECLTD.NS', 'SRF.NS',
    'MOTHERSON.NS', 'SHREECEM.NS', 'SIEMENS.NS', 'TORNTPHARM.NS', 'TRENT.NS',
    'TVSMOTOR.NS', 'UNITEDSPR.NS', 'VBL.NS', 'VEDL.NS', 'ZOMATO.NS'
]

import json
import os

ACTIVE_TRADES_FILE = "active_trades.json"

def load_active_trades():
    if os.path.exists(ACTIVE_TRADES_FILE):
        try:
            with open(ACTIVE_TRADES_FILE, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_active_trades(trades):
    with open(ACTIVE_TRADES_FILE, 'w') as f:
        json.dump(trades, f)

# Active Trades Tracker (Loaded from persistent storage)
ACTIVE_TRADES = load_active_trades() # Tracks {symbol: signal_dict}

async def evaluate_market_loop(pipeline, sentiment, logic, notifier):
    """
    Main loop that evaluates data, generates signals, and tracks open trades.
    """
    await asyncio.sleep(6) # Wait for initial data buffer to fill
    ist = pytz.timezone('Asia/Kolkata')
    
    eod_report_sent_today = False
    
    while True:
        try:
            # 1. Strict Market Hours Tracker
            now_ist = datetime.now(ist)
            day = now_ist.weekday()
            current_time = now_ist.time()
            market_open = datetime.strptime("09:15", "%H:%M").time()
            market_close = datetime.strptime("15:30", "%H:%M").time()
            
            # No-Trade Zones for Options Theta/Volatility Crush
            no_trade_start = datetime.strptime("09:30", "%H:%M").time()
            no_trade_end = datetime.strptime("14:30", "%H:%M").time()
            in_no_trade_zone = current_time < no_trade_start or current_time > no_trade_end
            
            # Reset EOD tracker at the start of a new day
            if current_time < market_open:
                eod_report_sent_today = False
            
            # Skip evaluations on Weekends and outside of NSE Market Hours (unless it's EOD Report time)!
            eod_time_start = datetime.strptime("16:00", "%H:%M").time()
            eod_time_end = datetime.strptime("16:15", "%H:%M").time()
            is_eod_window = eod_time_start <= current_time <= eod_time_end
            
            if day >= 5 or ((current_time < market_open or current_time > market_close) and not is_eod_window):
                await asyncio.sleep(60)
                continue
                
            # --- AUTOMATED EOD REPORT ---
            if is_eod_window and not eod_report_sent_today:
                logging.info("[EOD] Generating End of Day Market Report...")
                eod_report = logic.generate_eod_report(pipeline.market_data)
                await notifier.broadcast_eod_report(eod_report)
                eod_report_sent_today = True
                continue

            for symbol in SYMBOLS_TO_TRACK:
                mtfa_data = pipeline.get_latest_data(symbol)
                
                # Check for 5m safety limit since the strategies pivot on 5m entries
                if '5m' not in mtfa_data or len(mtfa_data['5m']) < 35:
                    continue
                    
                latest_price = mtfa_data['5m'].iloc[-1]['close']
                
                # 2. State Management & Trailing Stop Loss (TSL)
                if symbol in ACTIVE_TRADES:
                    trade = ACTIVE_TRADES[symbol]
                    completed = False
                    pnl_msg = ""
                    atr = trade.get('atr', 10.0)
                    
                    # --- EMERGENCY EXIT CHECK ---
                    emergency_exit, emergency_reason = logic.evaluate_active_trade(trade, mtfa_data)
                    if emergency_exit:
                        await notifier.broadcast_emergency_exit(symbol, emergency_reason)
                        del ACTIVE_TRADES[symbol]
                        save_active_trades(ACTIVE_TRADES)
                        continue
                    
                    if "BUY" in trade['action']:
                        # Step-TSL Logic: Trail stoploss by 1x ATR as price moves up
                        potential_tsl = latest_price - atr
                        if latest_price >= trade['entry'] + atr and potential_tsl > trade['stoploss']:
                            trade['stoploss'] = potential_tsl
                            save_active_trades(ACTIVE_TRADES)
                            await notifier.broadcast_tsl_update(symbol, trade['stoploss'])
                            
                        # Standard Exits
                        if latest_price >= trade['target']:
                            completed, pnl_msg = True, f"✅ TARGET HIT at {latest_price:.2f}"
                        elif latest_price <= trade['stoploss']:
                            completed, pnl_msg = True, f"❌ STOPLOSS HIT at {latest_price:.2f}"
                    else: # SELL
                        # Step-TSL Logic for Shorts
                        potential_tsl = latest_price + atr
                        if latest_price <= trade['entry'] - atr and potential_tsl < trade['stoploss']:
                            trade['stoploss'] = potential_tsl
                            save_active_trades(ACTIVE_TRADES)
                            await notifier.broadcast_tsl_update(symbol, trade['stoploss'])
                            
                        # Standard Exits
                        if latest_price <= trade['target']:
                            completed, pnl_msg = True, f"✅ TARGET HIT at {latest_price:.2f}"
                        elif latest_price >= trade['stoploss']:
                            completed, pnl_msg = True, f"❌ STOPLOSS HIT at {latest_price:.2f}"
                            
                    if completed:
                        await notifier.broadcast_trade_update(symbol, pnl_msg)
                        del ACTIVE_TRADES[symbol]
                        save_active_trades(ACTIVE_TRADES)
                        # Don't look for new signal for this symbol until next loop
                    
                    continue # Skip signal generation since it's actively tracked

                # 3. Anti-Spam: Max 3 Open Trades concurrently
                if len(ACTIVE_TRADES) >= 3:
                    continue

                # 4. Look for New Setup
                # Skip new trades in No-Trade zones or if the symbol is just for macro tracking (VIX)
                if in_no_trade_zone or symbol == '^INDIAVIX':
                    continue
                    
                # Preliminary check to save Sentiment API memory overhead
                vix_data = pipeline.get_latest_data('^INDIAVIX')
                tech_eval = logic.evaluate_technicals(symbol, mtfa_data)
                
                # Update confidence threshold dynamically based on India VIX
                logic.update_threshold_from_vix(vix_data)
                
                max_tech = max(tech_eval['bullish_points'], tech_eval['bearish_points'])
                
                # Only query sentiment (which maxes at 30 pts) if it's mathematically possible to trigger
                if max_tech + 30 > logic.confidence_threshold:
                    sent = await sentiment.analyze_symbol(symbol)
                    signal = logic.generate_signal(symbol, mtfa_data, sent)
                    
                    if signal:
                        ACTIVE_TRADES[symbol] = signal
                        save_active_trades(ACTIVE_TRADES)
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
    telegram_task = asyncio.create_task(notifier.start_interactive_polling(pipeline, logic, ACTIVE_TRADES))
    server_task = asyncio.create_task(start_dummy_server())
    eval_task = asyncio.create_task(evaluate_market_loop(pipeline, sentiment, logic, notifier))
    
    await asyncio.gather(stream_task, telegram_task, server_task, eval_task)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("System shutting down.")
