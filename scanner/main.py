from __future__ import annotations

import argparse
import time
from datetime import datetime, timedelta

from scanner.config import Settings
from scanner.notifications import NotificationError, send_discord_message
from scanner.scoring import ScanResult, classify_catalyst, score_candidate
from scanner.state import load_alert_state, save_alert_state
from scanner.yahoo_client import EASTERN, YahooClient, YahooError


def scan_yahoo(settings: Settings) -> list[ScanResult]:
    client = YahooClient()
    symbols = list(settings.scanner_symbols)
    if not symbols:
        symbols = client.mover_symbols(settings.max_symbols)

    quotes = client.quotes(symbols)
    results: list[ScanResult] = []
    for symbol, quote in quotes.items():
        gap_pct = ((quote.price - quote.previous_close) / quote.previous_close) * 100
        dollar_volume = quote.price * quote.volume

        if abs(gap_pct) < settings.min_gap_pct:
            continue
        if quote.volume < settings.min_premarket_volume:
            continue
        if dollar_volume < settings.min_dollar_volume:
            continue
        if quote.price < settings.min_price or quote.price > settings.max_price:
            continue

        try:
            news = client.recent_news(symbol, settings.news_lookback_hours)
        except YahooError as exc:
            print(f"{symbol}: {exc}")
            news = []
        catalyst, headline, catalyst_points, flags = classify_catalyst(news)
        score = score_candidate(gap_pct, quote.volume, dollar_volume, catalyst_points)

        if "no_news" in flags or "negative_catalyst" in flags:
            continue

        results.append(
            ScanResult(
                symbol=symbol,
                price=quote.price,
                previous_close=quote.previous_close,
                gap_pct=gap_pct,
                premarket_volume=quote.volume,
                dollar_volume=dollar_volume,
                catalyst=catalyst,
                headline=headline,
                score=score,
                flags=flags,
            )
        )

    results.sort(key=lambda item: (item.score, abs(item.gap_pct), item.dollar_volume), reverse=True)
    return results[: settings.result_limit]


def build_message(results: list[ScanResult], heading: str = "Strategy Scanner") -> str:
    timestamp = datetime.now(EASTERN).strftime("%-I:%M %p ET")
    if not results:
        return f"{heading} {timestamp}: no qualified movers found."

    lines = [f"{heading} {timestamp}", ""]
    for index, result in enumerate(results, start=1):
        lines.append(
            f"{index}. {result.symbol} {result.gap_pct:+.1f}% @ ${result.price:.2f} "
            f"| Vol {result.premarket_volume:,} | Score {result.score}"
        )
        lines.append(f"   Catalyst: {result.catalyst}")
        lines.append(f"   {result.headline[:120]}")
    return "\n".join(lines)


def run_scan(settings: Settings) -> list[ScanResult]:
    if settings.market_data_provider == "yahoo":
        return scan_yahoo(settings)
    raise YahooError(f"Unknown MARKET_DATA_PROVIDER: {settings.market_data_provider}")


def should_send_alert(settings: Settings, results: list[ScanResult]) -> tuple[bool, list[ScanResult], str]:
    now_et = datetime.now(EASTERN)
    trading_date = now_et.date().isoformat()
    state = load_alert_state(settings.scanner_state_path, trading_date)
    new_results = [result for result in results if result.symbol not in state.alerted_symbols]

    if not state.first_run_sent:
        state.first_run_sent = True
        state.alerted_symbols.update(result.symbol for result in results)
        save_alert_state(settings.scanner_state_path, state)
        return True, results, "First scheduled run"

    if new_results:
        state.alerted_symbols.update(result.symbol for result in new_results)
        save_alert_state(settings.scanner_state_path, state)
        return True, new_results, "New scanner hit"

    save_alert_state(settings.scanner_state_path, state)
    return False, [], "No new hits"


def send_notification(settings: Settings, message: str) -> None:
    send_discord_message(settings.discord_webhook_url, message)


def run_once(settings: Settings, *, notify_enabled: bool, quiet_repeats: bool) -> int:
    try:
        results = run_scan(settings)
    except YahooError as exc:
        print(f"Scan failed: {exc}")
        return 1

    if quiet_repeats:
        should_send, message_results, reason = should_send_alert(settings, results)
        print(f"{reason}: {len(message_results)} alert result(s).")
        if not should_send:
            return 0
        results = message_results

    message = build_message(results)
    print(message)

    if notify_enabled:
        try:
            send_notification(settings, message)
        except NotificationError as exc:
            print(f"Notification failed: {exc}")
            return 1
        print("Notification sent.")

    return 0


def next_run_time(settings: Settings, now: datetime | None = None) -> datetime | None:
    now_et = (now or datetime.now(EASTERN)).astimezone(EASTERN)
    start = now_et.replace(
        hour=settings.schedule_start_hour,
        minute=0,
        second=0,
        microsecond=0,
    )
    end = now_et.replace(
        hour=settings.schedule_end_hour,
        minute=0,
        second=0,
        microsecond=0,
    )

    if now_et > end:
        return None

    candidate = start
    while candidate < now_et:
        candidate += timedelta(minutes=settings.schedule_interval_minutes)

    return candidate if candidate <= end else None


def watch_schedule(settings: Settings) -> int:
    print(
        "Watching schedule: "
        f"{settings.schedule_start_hour}:00-{settings.schedule_end_hour}:00 ET "
        f"every {settings.schedule_interval_minutes} minutes."
    )

    while True:
        run_at = next_run_time(settings)
        if run_at is None:
            print("Schedule window is done for today.")
            return 0

        sleep_seconds = max(0.0, (run_at - datetime.now(EASTERN)).total_seconds())
        if sleep_seconds:
            print(f"Next scan at {run_at.strftime('%-I:%M %p ET')}.")
            time.sleep(sleep_seconds)

        status = run_once(settings, notify_enabled=True, quiet_repeats=True)
        if status != 0:
            return status
        time.sleep(1)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Find market movers and optionally send Discord alerts.")
    parser.add_argument("--notify", action="store_true", help="Send the scanner result to Discord.")
    parser.add_argument(
        "--test-discord",
        action="store_true",
        help="Send a test Discord notification and exit.",
    )
    parser.add_argument(
        "--send-sms",
        action="store_true",
        help="Deprecated alias for --notify.",
    )
    parser.add_argument(
        "--scheduled-run",
        action="store_true",
        help="Run once with quiet-repeat alert logic for cron/launchd.",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Run every 30 minutes from 10 AM to 2 PM ET and notify only first run/new hits.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    settings = Settings.from_env()

    if args.test_discord:
        message = f"Premarket scanner Discord test at {datetime.now(EASTERN).strftime('%-I:%M %p ET')}"
        try:
            send_notification(settings, message)
        except NotificationError as exc:
            print(f"Notification failed: {exc}")
            return 1
        print("Discord test notification sent.")
        return 0

    if args.watch:
        return watch_schedule(settings)

    return run_once(
        settings,
        notify_enabled=args.notify or args.send_sms or args.scheduled_run,
        quiet_repeats=args.scheduled_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
