from __future__ import annotations

import json
import re
import ssl
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


EASTERN = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


class YahooError(RuntimeError):
    pass


@dataclass(frozen=True)
class YahooQuote:
    symbol: str
    price: float
    previous_close: float
    volume: int


@dataclass(frozen=True)
class YahooNewsItem:
    title: str
    published_utc: str
    url: str


class YahooClient:
    def __init__(self, base_url: str = "https://query1.finance.yahoo.com") -> None:
        self.base_url = base_url.rstrip("/")
        self.ssl_context = _ssl_context()

    def _get(self, path: str, params: dict[str, str | int]) -> dict:
        url = f"{self.base_url}{path}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 premarket-scanner/0.1"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20, context=self.ssl_context) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise YahooError(f"Yahoo HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise YahooError(f"Yahoo request failed: {exc.reason}") from exc

    def _get_text_url(self, url: str) -> str:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 premarket-scanner/0.1"},
        )
        try:
            with urllib.request.urlopen(request, timeout=20, context=self.ssl_context) as response:
                return response.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise YahooError(f"HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise YahooError(f"request failed: {exc.reason}") from exc

    def mover_symbols(self, limit: int) -> list[str]:
        symbols: list[str] = []
        for screener in ("ta_topgainers", "ta_toplosers", "ta_mostactive"):
            try:
                html = self._get_text_url(f"https://finviz.com/screener.ashx?v=111&s={screener}")
            except YahooError:
                return DEFAULT_UNIVERSE[:limit]

            for symbol in re.findall(r"stock\?t=([A-Z][A-Z0-9.]*)", html):
                if "." in symbol:
                    continue
                if symbol not in symbols:
                    symbols.append(symbol)
                if len(symbols) >= limit:
                    return symbols
        return symbols

    def quotes(self, symbols: list[str]) -> dict[str, YahooQuote]:
        output: dict[str, YahooQuote] = {}
        for symbol in symbols:
            data = self._get(
                f"/v8/finance/chart/{urllib.parse.quote(symbol)}",
                {
                    "interval": "1d",
                    "range": "5d",
                },
            )
            results = data.get("chart", {}).get("result") or []
            if not results:
                continue
            meta = results[0].get("meta", {})
            price = meta.get("regularMarketPrice")
            previous_close = meta.get("chartPreviousClose") or meta.get("previousClose")
            volume = meta.get("regularMarketVolume") or 0
            if price is None or previous_close in (None, 0):
                continue
            output[symbol] = YahooQuote(
                symbol=symbol,
                price=float(price),
                previous_close=float(previous_close),
                volume=int(volume),
            )
        return output

    def recent_news(self, symbol: str, lookback_hours: int) -> list[YahooNewsItem]:
        html = self._get_text_url(f"https://finviz.com/quote.ashx?t={urllib.parse.quote(symbol)}")
        if "tab-link-news" not in html:
            html = self._get_text_url(f"https://finviz.com/stock?t={urllib.parse.quote(symbol)}")
        news: list[YahooNewsItem] = []
        for href, title in re.findall(r'<a href="([^"]+)"[^>]*class="tab-link-news"[^>]*>(.*?)</a>', html):
            clean_title = re.sub(r"<[^>]+>", "", title)
            news.append(
                YahooNewsItem(
                    title=clean_title.strip(),
                    published_utc=datetime.now(UTC).isoformat(),
                    url=href,
                )
            )
            if len(news) >= 5:
                break
        return news


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass

    try:
        from pip._vendor import certifi as pip_certifi
        return ssl.create_default_context(cafile=pip_certifi.where())
    except ImportError:
        return ssl.create_default_context()


DEFAULT_UNIVERSE = [
    "AAPL",
    "AMD",
    "AMZN",
    "ARM",
    "AVGO",
    "BA",
    "COIN",
    "GME",
    "GOOGL",
    "HOOD",
    "INTC",
    "META",
    "MSFT",
    "MSTR",
    "NFLX",
    "NVDA",
    "PLTR",
    "RIVN",
    "SMCI",
    "SOFI",
    "TSLA",
    "TSM",
    "UNH",
]
