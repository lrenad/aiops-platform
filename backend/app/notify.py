"""Slack notifications for incidents. Off unless SLACK_WEBHOOK_URL is set.

Send a test message with: docker compose exec backend python -m app.notify
"""
import logging
import os
import sys
from datetime import datetime

import httpx

# Anyone with this URL can post to the channel, so it must never be logged.
SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "").strip()

logger = logging.getLogger("uvicorn.error")


def escape(text: str) -> str:
    """Keep log text from being read as Slack markup, such as <!channel>."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def opened_message(incident: dict) -> str:
    return f":rotating_light: *Incident {incident['id']} opened*\n{escape(incident['summary'])}"


def resolved_message(incident: dict) -> str:
    lasted = datetime.fromisoformat(incident["last_seen_at"]) - datetime.fromisoformat(incident["created_at"])
    minutes = round(lasted.total_seconds() / 60)
    duration = f"about {minutes} min" if minutes else "less than a minute"
    return (
        f":white_check_mark: *Incident {incident['id']} resolved*\n"
        f"Peak CPU {incident['peak_value']:.1f}%, detections {incident['detections']}, lasted {duration}."
    )


def send_slack(text: str) -> bool:
    """Returns whether Slack accepted the message. Never raises, so a check cannot fail because of Slack."""
    if not SLACK_WEBHOOK_URL:
        return False
    try:
        response = httpx.post(SLACK_WEBHOOK_URL, json={"text": text}, timeout=5)
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        # Only the type, because the error text can contain the URL.
        logger.warning("Slack notification failed: %s", type(error).__name__)
        return False
    if response.status_code != 200:
        logger.warning("Slack notification failed: HTTP %s", response.status_code)
        return False
    return True


if __name__ == "__main__":
    if not SLACK_WEBHOOK_URL:
        sys.exit("SLACK_WEBHOOK_URL is not set.")
    if not send_slack(":wave: Test message from the AIOps platform."):
        sys.exit("Slack did not accept the message.")
    print("Test message sent.")
