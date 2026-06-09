from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: str = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _float_env(name: str, default: float) -> float:
    value = os.getenv(name)
    return default if value in (None, "") else float(value)


def _int_env(name: str, default: int) -> int:
    value = os.getenv(name)
    return default if value in (None, "") else int(value)


@dataclass(frozen=True)
class Settings:
    market_data_provider: str
    scanner_symbols: tuple[str, ...]
    max_symbols: int
    max_workers: int
    min_gap_pct: float
    min_premarket_volume: int
    min_dollar_volume: float
    min_price: float
    max_price: float
    news_lookback_hours: int
    result_limit: int
    schedule_start_hour: int
    schedule_end_hour: int
    schedule_interval_minutes: int
    scanner_state_path: str
    discord_webhook_url: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()
        symbols = tuple(
            symbol.strip().upper()
            for symbol in os.getenv("SCANNER_SYMBOLS", "").split(",")
            if symbol.strip()
        )
        return cls(
            market_data_provider=os.getenv("MARKET_DATA_PROVIDER", "yahoo").strip().lower(),
            scanner_symbols=symbols,
            max_symbols=_int_env("MAX_SYMBOLS", 20),
            max_workers=_int_env("MAX_WORKERS", 1),
            min_gap_pct=_float_env("MIN_GAP_PCT", 8.0),
            min_premarket_volume=_int_env("MIN_PREMARKET_VOLUME", 100_000),
            min_dollar_volume=_float_env("MIN_DOLLAR_VOLUME", 500_000.0),
            min_price=_float_env("MIN_PRICE", 1.0),
            max_price=_float_env("MAX_PRICE", 50.0),
            news_lookback_hours=_int_env("NEWS_LOOKBACK_HOURS", 48),
            result_limit=_int_env("RESULT_LIMIT", 10),
            schedule_start_hour=_int_env("SCHEDULE_START_HOUR", 10),
            schedule_end_hour=_int_env("SCHEDULE_END_HOUR", 14),
            schedule_interval_minutes=_int_env("SCHEDULE_INTERVAL_MINUTES", 30),
            scanner_state_path=os.getenv("SCANNER_STATE_PATH", ".scanner_state.json"),
            discord_webhook_url=os.getenv("DISCORD_WEBHOOK_URL", ""),
        )
