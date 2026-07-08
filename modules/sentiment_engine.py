from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
import asyncio
import aiohttp
from bs4 import BeautifulSoup

class SentimentEngine:
    def __init__(self):
        self.analyzer = SentimentIntensityAnalyzer()
        # The Economic Times (India) - Markets RSS Feed
        self.rss_url = "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"

    async def fetch_latest_news(self, symbol: str) -> str:
        """
        Fetches the absolute latest breaking news headline from The Economic Times (India) Markets RSS feed.
        """
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(self.rss_url, timeout=5) as response:
                    if response.status == 200:
                        content = await response.text()
                        # Parse the XML RSS feed
                        soup = BeautifulSoup(content, 'xml')
                        items = soup.find_all('item')
                        
                        if items:
                            # Return the title of the #1 most recent headline
                            return items[0].title.text
        except Exception as e:
            print(f"[SENTIMENT] Error fetching news: {e}")
            
        # Fallback if connection fails
        return "Market trading with relatively stable volatility."



    def score_sentiment(self, headline: str) -> dict:
        """
        Uses VADER (or FinBERT in prod) to classify the 'compound' score of the headline.
        """
        scores = self.analyzer.polarity_scores(headline)
        compound = scores['compound']
        
        # Customize thresholds for Indian Equities
        if compound >= 0.05:
            classification = "BULLISH"
        elif compound <= -0.05:
            classification = "BEARISH"
        else:
            classification = "NEUTRAL"
            
        return {
            "headline": headline,
            "score": compound,
            "classification": classification
        }

    async def analyze_symbol(self, symbol: str) -> dict:
        headline = await self.fetch_latest_news(symbol)
        return self.score_sentiment(headline)
