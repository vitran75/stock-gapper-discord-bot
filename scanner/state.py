from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class AlertState:
    trading_date: str
    first_run_sent: bool
    alerted_symbols: set[str]


def load_alert_state(path: str, trading_date: str) -> AlertState:
    state_path = Path(path)
    if not state_path.exists():
        return AlertState(trading_date=trading_date, first_run_sent=False, alerted_symbols=set())

    try:
        data = json.loads(state_path.read_text())
    except json.JSONDecodeError:
        return AlertState(trading_date=trading_date, first_run_sent=False, alerted_symbols=set())

    if data.get("trading_date") != trading_date:
        return AlertState(trading_date=trading_date, first_run_sent=False, alerted_symbols=set())

    return AlertState(
        trading_date=trading_date,
        first_run_sent=bool(data.get("first_run_sent", False)),
        alerted_symbols=set(data.get("alerted_symbols", [])),
    )


def save_alert_state(path: str, state: AlertState) -> None:
    state_path = Path(path)
    state_path.write_text(
        json.dumps(
            {
                "trading_date": state.trading_date,
                "first_run_sent": state.first_run_sent,
                "alerted_symbols": sorted(state.alerted_symbols),
            },
            indent=2,
        )
        + "\n"
    )
