#!/usr/bin/env bash
set -euo pipefail

python3 - <<'PY'
from __future__ import annotations

import html
import json
import re
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


YAHOO_GAINERS_URL = "https://finance.yahoo.com/markets/stocks/gainers/"
FINVIZ_GAINERS_URL = "https://finviz.com/screener.ashx?v=111&s=ta_topgainers&f=cap_largeover"
BENZINGA_QUOTE_URL = "https://www.benzinga.com/quote/{symbol}"
FINVIZ_QUOTE_URL = "https://finviz.com/quote.ashx?t={symbol}"
EASTERN = ZoneInfo("America/New_York")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0 Safari/537.36"
)
SSL_CONTEXT = None


@dataclass(frozen=True)
class Gapper:
    symbol: str
    price: float
    gap_pct: float
    premarket_volume: int


def fetch_text(url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(request, timeout=30, context=ssl_context()) as response:
        return response.read().decode("utf-8", errors="replace")


def ssl_context() -> ssl.SSLContext:
    global SSL_CONTEXT
    if SSL_CONTEXT is not None:
        return SSL_CONTEXT

    try:
        import certifi
        SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
        return SSL_CONTEXT
    except ImportError:
        pass

    try:
        from pip._vendor import certifi as pip_certifi
        SSL_CONTEXT = ssl.create_default_context(cafile=pip_certifi.where())
        return SSL_CONTEXT
    except ImportError:
        SSL_CONTEXT = ssl.create_default_context()
        return SSL_CONTEXT


def as_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, dict):
        for key in ("raw", "fmt", "longFmt"):
            parsed = as_float(value.get(key))
            if parsed is not None:
                return parsed
        return None
    if isinstance(value, (int, float)):
        return float(value)
    cleaned = str(value).replace(",", "").replace("%", "").replace("$", "").strip()
    if not cleaned or cleaned in {"-", "N/A"}:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def as_int(value: Any) -> int | None:
    parsed = as_float(value)
    if parsed is None:
        return None
    return int(parsed)


def walk_json(value: Any):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_json(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_json(child)


def extract_json_objects(page: str) -> list[Any]:
    objects: list[Any] = []
    for pattern in (
        r'<script[^>]+id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        r'<script[^>]+type="application/json"[^>]*>(.*?)</script>',
    ):
        for match in re.findall(pattern, page, flags=re.DOTALL | re.IGNORECASE):
            try:
                objects.append(json.loads(html.unescape(match)))
            except json.JSONDecodeError:
                continue
    return objects


def parse_yahoo_gainers(page: str) -> list[Gapper]:
    rows: dict[str, Gapper] = {}

    for root in extract_json_objects(page):
        for obj in walk_json(root):
            symbol = obj.get("symbol") or obj.get("ticker")
            if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z][A-Z0-9.]{0,9}", symbol):
                continue

            price = (
                as_float(obj.get("regularMarketPrice"))
                or as_float(obj.get("price"))
                or as_float(obj.get("regularMarketLastPrice"))
            )
            gap_pct = (
                as_float(obj.get("regularMarketChangePercent"))
                or as_float(obj.get("percentChange"))
                or as_float(obj.get("changePercent"))
            )
            volume = (
                as_int(obj.get("regularMarketVolume"))
                or as_int(obj.get("volume"))
                or as_int(obj.get("premarketVolume"))
            )

            if price is None or gap_pct is None or volume is None:
                continue
            if gap_pct > 5 and price > 3 and volume > 50_000:
                rows[symbol] = Gapper(symbol=symbol, price=price, gap_pct=gap_pct, premarket_volume=volume)

    if rows:
        return sorted(rows.values(), key=lambda item: item.gap_pct, reverse=True)[:10]

    # Fallback for table-rendered HTML. Kept intentionally narrow to avoid false positives.
    table_rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page, flags=re.DOTALL | re.IGNORECASE)
    for row in table_rows:
        text = re.sub(r"<[^>]+>", " ", row)
        text = html.unescape(re.sub(r"\s+", " ", text)).strip()
        symbol_match = re.search(r"\b([A-Z][A-Z0-9.]{0,9})\b", text)
        numbers = re.findall(r"[-+]?\$?[\d,.]+%?", text)
        if not symbol_match or len(numbers) < 3:
            continue
        symbol = symbol_match.group(1)
        numeric = [as_float(item) for item in numbers]
        numeric = [item for item in numeric if item is not None]
        if len(numeric) < 3:
            continue
        price, gap_pct, volume = numeric[0], numeric[1], int(numeric[-1])
        if gap_pct > 5 and price > 3 and volume > 50_000:
            rows[symbol] = Gapper(symbol=symbol, price=price, gap_pct=gap_pct, premarket_volume=volume)

    return sorted(rows.values(), key=lambda item: item.gap_pct, reverse=True)[:10]


def parse_finviz_gainers(page: str) -> list[Gapper]:
    rows: dict[str, Gapper] = {}
    pattern = re.compile(
        r'data-boxover-ticker="(?P<symbol>[A-Z][A-Z0-9.]*)".*?'
        r'<span class="color-text is-positive">(?P<price>[\d,.]+)</span>.*?'
        r'<span class="color-text is-positive">(?P<gap>[\d,.]+)%</span>.*?'
        r'<a href="stock\?t=(?P=symbol)[^"]*"[^>]*>(?P<volume>[\d,]+)</a>',
        flags=re.DOTALL,
    )
    for match in pattern.finditer(page):
        symbol = match.group("symbol")
        if "." in symbol:
            continue
        price = as_float(match.group("price"))
        gap_pct = as_float(match.group("gap"))
        volume = as_int(match.group("volume"))
        if price is None or gap_pct is None or volume is None:
            continue
        if gap_pct > 5 and price > 3 and volume > 50_000:
            rows[symbol] = Gapper(symbol=symbol, price=price, gap_pct=gap_pct, premarket_volume=volume)
    return sorted(rows.values(), key=lambda item: item.gap_pct, reverse=True)[:10]


def clean_text(value: str) -> str:
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value)
    return re.sub(r"\s+", " ", value).strip()


def benzinga_catalyst(symbol: str) -> tuple[str | None, list[str]]:
    try:
        page = fetch_text(BENZINGA_QUOTE_URL.format(symbol=urllib.request.pathname2url(symbol)))
    except Exception:
        return None, []

    headlines: list[str] = []
    seen: set[str] = set()

    for pattern in (
        r'"headline"\s*:\s*"([^"]+)"',
        r'"title"\s*:\s*"([^"]+)"',
        r'<a[^>]+href="[^"]*/news/[^"]*"[^>]*>(.*?)</a>',
    ):
        for raw in re.findall(pattern, page, flags=re.DOTALL | re.IGNORECASE):
            title = clean_text(raw)
            if not title or title in seen or len(title) < 12:
                continue
            generic_fragments = (
                "Stock Price, Quote, News & History",
                "Large Cap Stocks",
                "Mid Cap Stocks",
                "Small Cap Stocks",
                "Small-Cap Stocks",
                "Best Stocks",
                "Benzinga",
            )
            if any(fragment in title for fragment in generic_fragments):
                continue
            if symbol.upper() not in title.upper():
                continue
            seen.add(title)
            headlines.append(title)
            if len(headlines) >= 2:
                break
        if len(headlines) >= 2:
            break

    catalyst = None
    if headlines:
        first = headlines[0].rstrip(".")
        catalyst = first if len(first) <= 180 else first[:177].rstrip() + "..."

    return catalyst, headlines[:2]


def finviz_catalyst(symbol: str) -> tuple[str | None, list[str]]:
    try:
        page = fetch_text(FINVIZ_QUOTE_URL.format(symbol=urllib.request.pathname2url(symbol)))
    except Exception:
        return None, []

    headlines: list[str] = []
    seen: set[str] = set()
    for raw in re.findall(r'<a[^>]*class="tab-link-news"[^>]*>(.*?)</a>', page, flags=re.DOTALL | re.IGNORECASE):
        title = clean_text(raw)
        if not title or title in seen or len(title) < 12:
            continue
        seen.add(title)
        headlines.append(title)
        if len(headlines) >= 2:
            break

    catalyst = None
    if headlines:
        first = headlines[0].rstrip(".")
        catalyst = first if len(first) <= 180 else first[:177].rstrip() + "..."
    return catalyst, headlines[:2]


def lookup_catalyst(symbol: str) -> tuple[str | None, list[str]]:
    catalyst, headlines = benzinga_catalyst(symbol)
    if catalyst or headlines:
        return catalyst, headlines
    return finviz_catalyst(symbol)


def main() -> int:
    scanned_at = datetime.now(EASTERN)
    output_path = Path(f"premarket_gappers_{scanned_at.date().isoformat()}.json")

    try:
        yahoo_page = fetch_text(YAHOO_GAINERS_URL)
        gappers = parse_yahoo_gainers(yahoo_page)
        if not gappers:
            finviz_page = fetch_text(FINVIZ_GAINERS_URL)
            gappers = parse_finviz_gainers(finviz_page)
    except Exception as exc:
        print(f"Scan failed fetching/parsing Yahoo gainers: {exc}", file=sys.stderr)
        return 1

    output_gappers = []
    for rank, gapper in enumerate(gappers, start=1):
        catalyst, headlines = lookup_catalyst(gapper.symbol)
        output_gappers.append(
            {
                "rank": rank,
                "symbol": gapper.symbol,
                "price": round(gapper.price, 4),
                "gap_pct": round(gapper.gap_pct, 4),
                "premarket_volume": gapper.premarket_volume,
                "catalyst": catalyst,
                "headlines": headlines,
            }
        )

    payload = {
        "scanned_at": scanned_at.isoformat(),
        "gappers": output_gappers,
    }
    output_path.write_text(json.dumps(payload, indent=2) + "\n")

    top = output_gappers[:3]
    if top:
        top_summary = ", ".join(
            f"{item['symbol']} ({item['gap_pct']}%) — {item['catalyst'] or 'no catalyst found'}"
            for item in top
        )
    else:
        top_summary = "none"
    print(f"Today's Gappers: {len(output_gappers)} names. Top: {top_summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY
