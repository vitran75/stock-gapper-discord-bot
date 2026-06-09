from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class NewsItem(Protocol):
    title: str


POSITIVE_CATALYSTS = {
    "approval": "regulatory approval",
    "fda": "FDA / biotech",
    "phase": "clinical trial",
    "trial": "clinical trial",
    "merger": "merger / acquisition",
    "acquisition": "merger / acquisition",
    "buyout": "merger / acquisition",
    "earnings": "earnings",
    "guidance": "guidance",
    "contract": "contract / deal",
    "partnership": "partnership",
    "collaboration": "partnership",
    "launch": "product launch",
}

NEGATIVE_CATALYSTS = {
    "offering": "offering / dilution",
    "registered direct": "offering / dilution",
    "warrant": "warrants / dilution",
    "reverse split": "reverse split",
    "delisting": "delisting risk",
}


@dataclass(frozen=True)
class ScanResult:
    symbol: str
    price: float
    previous_close: float
    gap_pct: float
    premarket_volume: int
    dollar_volume: float
    catalyst: str
    headline: str
    score: int
    flags: tuple[str, ...]


def classify_catalyst(news: list[NewsItem]) -> tuple[str, str, int, tuple[str, ...]]:
    if not news:
        return "no fresh news found", "", -20, ("no_news",)

    title = news[0].title
    normalized = title.lower()
    flags: list[str] = []

    for keyword, label in NEGATIVE_CATALYSTS.items():
        if keyword in normalized:
            return label, title, -35, ("negative_catalyst",)

    for keyword, label in POSITIVE_CATALYSTS.items():
        if keyword in normalized:
            return label, title, 25, tuple(flags)

    return "news catalyst", title, 10, tuple(flags)


def score_candidate(gap_pct: float, volume: int, dollar_volume: float, catalyst_points: int) -> int:
    score = 0
    score += min(35, int(abs(gap_pct) * 1.2))
    score += min(25, int(volume / 100_000) * 3)
    score += min(20, int(dollar_volume / 500_000) * 4)
    score += catalyst_points
    return max(0, min(100, score))
