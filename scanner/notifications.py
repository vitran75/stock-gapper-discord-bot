from __future__ import annotations

import json
import ssl
import urllib.request


class NotificationError(RuntimeError):
    pass


def send_discord_message(webhook_url: str, body: str) -> None:
    if not webhook_url:
        raise NotificationError("Missing DISCORD_WEBHOOK_URL")

    payload = json.dumps(
        {
            "content": body[:1900],
            "allowed_mentions": {"parse": []},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "premarket-scanner/0.1",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=20, context=_ssl_context()) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise NotificationError(f"Discord HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise NotificationError(f"Discord request failed: {exc.reason}") from exc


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
