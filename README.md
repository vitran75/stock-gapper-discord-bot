# Stock Gapper Discord Bot

A scheduled large-cap stock gappers scanner that saves daily JSON results and sends the scanner output to Discord.

## What It Does

- Finds today's large-cap stock gainers.
- Filters for price, gap percent, and volume.
- Looks up catalyst/headline context from Benzinga and Finviz.
- Saves `premarket_gappers_YYYY-MM-DD.json`.
- Sends the full scanner result to Discord when run by the daily scheduler.

## Data Sources

- Yahoo Finance gainers page
- Finviz large-cap gainers fallback
- Benzinga quote pages for catalysts
- Finviz quote-page news fallback

These are free public sources and should be treated as best-effort data.

## Setup

```bash
cp .env.example .env
```

Add your Discord webhook:

```bash
DISCORD_WEBHOOK_URL=<your-discord-webhook-url>
```

To create a Discord webhook:

1. Open Discord and create a private server or private channel.
2. Channel settings -> Integrations -> Webhooks -> New Webhook.
3. Copy the webhook URL into `.env`.
4. Enable mobile push notifications for that Discord channel.

## Run Manually

```bash
./premarket_gappers.sh
```

Output example:

```text
Today's Gappers: 6 names. Top: DKNG (10.42%) — DraftKings Shares Jump...
```

## Scheduled Run

The guarded runner is:

```bash
scripts/run_daily_gappers.sh
```

It is designed for macOS `launchd` and enforces:

- weekdays only
- no runs before 8:30 AM New York time
- no runs at or after 4:00 PM New York time
- no duplicate run on the same day
- catch-up execution if the laptop wakes later before market close

The LaunchAgent template is:

```text
scripts/com.vitran.premarket-gappers.plist
```

## Output Schema

```json
{
  "scanned_at": "",
  "gappers": [
    {
      "rank": 1,
      "symbol": "AAPL",
      "price": 175.2,
      "gap_pct": 7.5,
      "premarket_volume": 1200000,
      "catalyst": "Beat Q1 earnings, raised FY guidance",
      "headlines": ["Apple Reports Strong Q1", "Analysts Boost Price Targets"]
    }
  ]
}
```
<img width="2132" height="1246" alt="image" src="https://github.com/user-attachments/assets/3572206e-f676-49fe-a4f3-b1412dc82ed1" />

