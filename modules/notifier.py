import asyncio
from datetime import datetime, timedelta
import logging
import json
import os
from telegram import Bot

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class TelegramNotifier:
    def __init__(self, token: str):
        self.bot = Bot(token=token) if token and token != 'your_telegram_bot_token_here' else None
        self.cooldowns = {}
        self.cooldown_minutes = 15
        
        # Subscriber Storage
        self.subscribers_file = os.path.join('config', 'subscribers.json')
        self._ensure_file()
        self.last_update_id = 0

    def _ensure_file(self):
        if not os.path.exists('config'):
            os.makedirs('config')
        if not os.path.exists(self.subscribers_file):
            with open(self.subscribers_file, 'w') as f:
                json.dump([], f)

    def get_subscribers(self):
        try:
            with open(self.subscribers_file, 'r') as f:
                subs = json.load(f)
        except Exception:
            subs = []
            
        # Add the persistent Admin ID if set in the environment (protects against Render restarts)
        admin_id = os.getenv('ADMIN_CHAT_ID')
        if admin_id:
            try:
                # Handle string conversion securely
                admin_id = int(admin_id)
                if admin_id not in subs:
                    subs.append(admin_id)
            except ValueError:
                pass
                
        return subs

    def add_subscriber(self, chat_id):
        subs = self.get_subscribers()
        if chat_id not in subs:
            subs.append(chat_id)
            with open(self.subscribers_file, 'w') as f:
                json.dump(subs, f)
            logger.info(f"New user subscribed! Chat ID: {chat_id}")

    async def start_interactive_polling(self, pipeline, logic, active_trades):
        """
        Runs in the background to handle interactive Telegram commands.
        """
        logger.info("[TELEGRAM] Listening for commands...")
        while True:
            if self.bot:
                try:
                    updates = await self.bot.get_updates(offset=self.last_update_id, timeout=10)
                    for update in updates:
                        self.last_update_id = update.update_id + 1
                        if update.message and update.message.text:
                            text = update.message.text.strip()
                            chat_id = update.message.chat_id
                            
                            if text == '/start':
                                self.add_subscriber(chat_id)
                                welcome_msg = (
                                    "👋 **Welcome to the Indian Trading Bot!**\n\n"
                                    "You are now subscribed to live automated trade alerts.\n"
                                    "Send `/help` to see what else I can do for you."
                                )
                                await self.bot.send_message(chat_id=chat_id, text=welcome_msg, parse_mode='Markdown')
                                
                            elif text == '/help':
                                help_msg = (
                                    "🛠️ **Available Commands:**\n\n"
                                    "🚀 `/start` - Subscribe to automated alerts\n"
                                    "🆘 `/help` - Show this menu\n"
                                    "🟢 `/status` - Check if the bot is online and scanning\n"
                                    "📂 `/trades` - View all currently open live trades\n"
                                    "📊 `/report` - Generate an instant EOD Market Report"
                                )
                                await self.bot.send_message(chat_id=chat_id, text=help_msg, parse_mode='Markdown')
                                
                            elif text == '/status':
                                status_msg = (
                                    f"🟢 **Bot Status: LIVE**\n"
                                    f"📡 Tracking {len(pipeline.symbols)} assets in real-time.\n"
                                    f"💼 Active Open Trades: {len(active_trades)}"
                                )
                                await self.bot.send_message(chat_id=chat_id, text=status_msg, parse_mode='Markdown')
                                
                            elif text == '/trades':
                                if not active_trades:
                                    await self.bot.send_message(chat_id=chat_id, text="📂 **No active trades currently open.**", parse_mode='Markdown')
                                else:
                                    trade_msg = "📂 **CURRENTLY OPEN TRADES:**\n\n"
                                    for sym, trade in active_trades.items():
                                        trade_msg += (
                                            f"📈 **{sym}** ({trade['action']})\n"
                                            f"Entry: {trade['entry']:.2f}\n"
                                            f"🛑 Trailing SL: {trade['stoploss']:.2f}\n"
                                            f"🏁 Target: {trade['target']:.2f}\n"
                                            f"➖➖➖➖➖➖➖➖➖➖➖➖➖➖\n"
                                        )
                                    await self.bot.send_message(chat_id=chat_id, text=trade_msg, parse_mode='Markdown')
                                    
                            elif text == '/report':
                                await self.bot.send_message(chat_id=chat_id, text="⏳ *Generating Macro EOD Report... Please wait.*", parse_mode='Markdown')
                                report_data = logic.generate_eod_report(pipeline.market_data)
                                report_msg = self.format_eod_report(report_data)
                                await self.bot.send_message(chat_id=chat_id, text=report_msg, parse_mode='Markdown')
                                
                except Exception as e:
                    logger.error(f"Polling error: {e}")
            await asyncio.sleep(2)

    def _can_send(self, symbol: str) -> bool:
        """
        Checks if the 15-minute cooldown period has passed for the given symbol.
        """
        now = datetime.now()
        if symbol in self.cooldowns:
            if now < self.cooldowns[symbol]:
                return False
        return True

    async def broadcast_trade_update(self, symbol: str, status_msg: str):
        """
        Sends an update when a tracked trade is completed (Target or SL hit).
        """
        msg = f"🔔 **TRADE COMPLETED:** {symbol}\n{status_msg}\n\n*System is now looking for a new setup...*"
        logger.info(f"Trade Update:\n{msg}")
        
        if self.bot:
            subscribers = self.get_subscribers()
            for user_id in subscribers:
                try:
                    await self.bot.send_message(chat_id=user_id, text=msg, parse_mode='Markdown')
                except Exception:
                    pass

    async def broadcast_emergency_exit(self, symbol: str, reason: str):
        """
        Sends an alert when the logic engine detects a structural break against an open position.
        """
        msg = f"🚨 **EMERGENCY EXIT TRIGGERED:** {symbol}\n{reason}\n*Closing trade immediately to protect capital!*"
        logger.info(f"Emergency Exit:\n{msg}")
        
        if self.bot:
            subscribers = self.get_subscribers()
            for user_id in subscribers:
                try:
                    await self.bot.send_message(chat_id=user_id, text=msg, parse_mode='Markdown')
                except Exception:
                    pass

    async def broadcast_tsl_update(self, symbol: str, new_stop: float):
        """
        Pings exactly when the stoploss has dynamically trailed to entry (Break-even).
        """
        msg = f"🛡️ **TSL ACTIVATED:** {symbol}\nStoploss has been trailed to Break-Even at {new_stop:.2f}.\n*This trade is now risk-free!*"
        logger.info(f"TSL Update:\n{msg}")
        
        if self.bot:
            subscribers = self.get_subscribers()
            for user_id in subscribers:
                try:
                    await self.bot.send_message(chat_id=user_id, text=msg, parse_mode='Markdown')
                except Exception:
                    pass

    async def broadcast_signal(self, signal: dict):
        """
        Broadcasts the New Signal to ALL subscribed Telegram users.
        """
        symbol = signal['symbol']
        
        if not self._can_send(symbol):
            logger.info(f"Signal suppressed for {symbol} due to cooldown.")
            return

        basis_str = "\n- ".join(signal['basis'])
        
        # Format the F&O Recommendation separately
        opt_recc = ""
        if signal.get('options_suggestion'):
            opt_recc = f"💡 **F&O PLAY:** Buy {signal['options_suggestion']}\n─────────────────\n"

        msg = (
            f"🚀 **NEW ALGO SIGNAL GENERATED** 🚀\n\n"
            f"{opt_recc}"
            f"📈 **Spot Symbol:** {symbol}\n"
            f"⚡ **Action:** {signal['action']}\n"
            f"🎯 **Confidence:** {signal['confidence']:.1f}%\n"
            f"➖➖➖➖➖➖➖➖➖➖➖➖➖➖\n"
            f"🟢 **Entry Zone:** {signal['entry_zone']}\n"
            f"🏁 **Given Target:** {signal['target']:.2f}\n"
            f"🛑 **Stoploss:** {signal['stoploss']:.2f}\n"
            f"⏳ **Time Horizon:** {signal['duration']}\n"
            f"➖➖➖➖➖➖➖➖➖➖➖➖➖➖\n"
            f"**Reason behind Trade:**\n- {basis_str}\n\n"
            f"*System is now tracking this trade automatically.*"
        )
        
        logger.info(f"Broadcasting Signal to all subscribers:\n{msg}")

        # Send via Telegram to EVERY subscriber
        if self.bot:
            subscribers = self.get_subscribers()
            if not subscribers:
                logger.warning("No users are subscribed to receive the signal.")
            
            for user_id in subscribers:
                try:
                    await self.bot.send_message(chat_id=user_id, text=msg, parse_mode='Markdown')
                except Exception as e:
                    logger.error(f"Failed to send message to {user_id}: {e}")
        else:
            logger.warning("Telegram Bot Token is required.")

        # Update cooldown
        self.cooldowns[symbol] = datetime.now() + timedelta(minutes=self.cooldown_minutes)

    def format_eod_report(self, report: dict) -> str:
        msg = "📊 **END OF DAY MARKET REPORT** 📊\n\n"
        if report.get("indices"):
            msg += "🏛️ **INDEX LEVELS FOR TOMORROW:**\n"
            for idx in report["indices"]:
                msg += (
                    f"**{idx['symbol']}** ({idx['bias']})\n"
                    f"Close: {idx['close']:.2f}\n"
                    f"📈 Res: {idx['resistance']:.2f} | 📉 Sup: {idx['support']:.2f}\n"
                    f"➖➖➖➖➖➖➖➖➖➖➖➖➖➖\n"
                )
        if report.get("watchlist"):
            msg += "\n🔥 **TOP WATCHLIST FOR TOMORROW:**\n"
            for stock in report["watchlist"]:
                msg += f"• **{stock['symbol']}**: {stock['setup']} (Close: {stock['close']:.2f})\n"
        else:
            msg += "\n*No major stock setups detected for tomorrow.*"
        return msg

    async def broadcast_eod_report(self, report: dict):
        """
        Sends the End of Day (EOD) Market Report to subscribers.
        """
        msg = self.format_eod_report(report)
        logger.info(f"Broadcasting EOD Report:\n{msg}")
        
        if self.bot:
            subscribers = self.get_subscribers()
            for user_id in subscribers:
                try:
                    await self.bot.send_message(chat_id=user_id, text=msg, parse_mode='Markdown')
                except Exception:
                    pass
