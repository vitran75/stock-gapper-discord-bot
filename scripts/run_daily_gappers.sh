#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="/Users/vitran/Desktop/PreMarket_Scanner"
STATE_DIR="$PROJECT_DIR/.scanner_runtime"
LAST_RUN_FILE="$STATE_DIR/last_gappers_run_date"
LOCK_DIR="$STATE_DIR/gappers.lock"
LOG_FILE="$STATE_DIR/gappers.log"
ENV_FILE="$PROJECT_DIR/.env"

mkdir -p "$STATE_DIR"

exec >>"$LOG_FILE" 2>&1

echo "[$(date)] daily gappers guard started"

ny_date="$(TZ=America/New_York date +%F)"
ny_weekday="$(TZ=America/New_York date +%u)"
ny_hhmm="$(TZ=America/New_York date +%H%M)"

if [[ "$ny_weekday" -gt 5 ]]; then
  echo "[$(date)] skip: weekend in New York"
  exit 0
fi

if [[ "$ny_hhmm" < "0830" ]]; then
  echo "[$(date)] skip: before 8:30 AM ET"
  exit 0
fi

if [[ "$ny_hhmm" > "1600" || "$ny_hhmm" == "1600" ]]; then
  echo "[$(date)] skip: after market close ET; data considered stale"
  exit 0
fi

if [[ -f "$LAST_RUN_FILE" ]] && [[ "$(cat "$LAST_RUN_FILE")" == "$ny_date" ]]; then
  echo "[$(date)] skip: already ran for $ny_date"
  exit 0
fi

if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  echo "[$(date)] skip: another run is active"
  exit 0
fi
trap 'rmdir "$LOCK_DIR"' EXIT

cd "$PROJECT_DIR"

summary="$(./premarket_gappers.sh)"
echo "$summary"
result_file="$PROJECT_DIR/premarket_gappers_${ny_date}.json"

if [[ -f "$ENV_FILE" ]]; then
  discord_webhook_url="$(
    awk -F= '
      $1 == "DISCORD_WEBHOOK_URL" {
        sub(/^[[:space:]]+/, "", $2)
        sub(/[[:space:]]+$/, "", $2)
        print $2
        exit
      }
    ' "$ENV_FILE"
  )"
else
  discord_webhook_url=""
fi

if [[ -n "$discord_webhook_url" ]]; then
  DISCORD_WEBHOOK_URL="$discord_webhook_url" SUMMARY="$summary" RESULT_FILE="$result_file" python3 - <<'PY'
from __future__ import annotations

import json
import os
import ssl
import urllib.request


def ssl_context() -> ssl.SSLContext:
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


webhook_url = os.environ["DISCORD_WEBHOOK_URL"]
summary = os.environ["SUMMARY"]
result_file = os.environ["RESULT_FILE"]

with open(result_file, "r", encoding="utf-8") as handle:
    result = json.load(handle)

lines = [summary, ""]
for gapper in result.get("gappers", []):
    catalyst = gapper.get("catalyst") or "No catalyst found"
    lines.append(
        f"{gapper['rank']}. {gapper['symbol']} "
        f"+{gapper['gap_pct']}% | ${gapper['price']} | Vol {gapper['premarket_volume']:,}"
    )
    lines.append(f"   Catalyst: {catalyst}")
    headlines = gapper.get("headlines") or []
    for headline in headlines[:2]:
        lines.append(f"   - {headline}")

content = "\n".join(lines)
payload = json.dumps({"content": content[:1900], "allowed_mentions": {"parse": []}}).encode("utf-8")
request = urllib.request.Request(
    webhook_url,
    data=payload,
    headers={"Content-Type": "application/json", "User-Agent": "premarket-scanner/0.1"},
    method="POST",
)
with urllib.request.urlopen(request, timeout=20, context=ssl_context()) as response:
    response.read()
PY
  echo "[$(date)] discord scanner result sent"
else
  echo "[$(date)] skip discord: DISCORD_WEBHOOK_URL missing"
fi

printf '%s\n' "$ny_date" > "$LAST_RUN_FILE"

echo "[$(date)] daily gappers completed for $ny_date"
