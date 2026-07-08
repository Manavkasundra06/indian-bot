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
        with open(self.subscribers_file, 'r') as f:
            return json.load(f)

    def add_subscriber(self, chat_id):
        subs = self.get_subscribers()
        if chat_id not in subs:
            subs.append(chat_id)
            with open(self.subscribers_file, 'w') as f:
                json.dump(subs, f)
            logger.info(f"New user subscribed! Chat ID: {chat_id}")

    async def poll_new_users(self):
        """
        Runs in the background to register anyone who texts '/start' to the bot.
        """
        logger.info("[TELEGRAM] Listening for new users...")
        while True:
            if self.bot:
                try:
                    updates = await self.bot.get_updates(offset=self.last_update_id, timeout=10)
                    for update in updates:
                        self.last_update_id = update.update_id + 1
                        if update.message and update.message.text == '/start':
                            chat_id = update.message.chat_id
                            self.add_subscriber(chat_id)
                            welcome_msg = "welcome to the bot"
                            await self.bot.send_message(chat_id=chat_id, text=welcome_msg)
                except Exception as e:
                    logger.error(f"Polling error: {e}")
            await asyncio.sleep(5)

    def _can_send(self, symbol: str) -> bool:
        """
        Checks if the 15-minute cooldown period has passed for the given symbol.
        """
        now = datetime.now()
        if symbol in self.cooldowns:
            if now < self.cooldowns[symbol]:
                return False
        return True

    async def broadcast_signal(self, signal: dict):
        """
        Broadcasts the signal to ALL subscribed Telegram users.
        """
        symbol = signal['symbol']
        
        if not self._can_send(symbol):
            logger.info(f"Signal suppressed for {symbol} due to cooldown.")
            return

        basis_str = "\n- ".join(signal['basis'])
        timestamp = (datetime.now() + timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S")
        
        msg = (
            f"🚨 **TRADING SIGNAL (ADVISORY ONLY)** 🚨\n\n"
            f"**Symbol:** {symbol}\n"
            f"**Action:** {signal['action']}\n"
            f"**Confidence:** {signal['confidence']:.2f}%\n\n"
            f"**Basis for Signal:**\n- {basis_str}\n\n"
            f"**Target Move Time:** {timestamp} (Estimated)\n"
            f"\n*Note: This bot does not execute trades. Trade at your own risk.*"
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
            logger.warning("Telegram Bot Token holds 'your_telegram_bot_token_here'. Valid token required.")

        # Update cooldown
        self.cooldowns[symbol] = datetime.now() + timedelta(minutes=self.cooldown_minutes)
