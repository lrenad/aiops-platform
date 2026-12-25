"""Rule-based incident summaries: what the application logs said around an anomaly."""
import re
from collections import Counter

WINDOW_MINUTES = 5
MAX_LOG_LINES = 5000  # Loki's default limit for one query
TOP_MESSAGES = 3
MIN_CHANGE = 5  # ignore changes smaller than this many errors

# Application containers only. The monitoring tools log their own errors.
LOG_QUERY = (
    '{service=~".+", service!~"alloy|backend|grafana|loki|prometheus"}'
    ' |~ "\\\\b(ERROR|WARNING)\\\\b"'
)
LEVEL = re.compile(r"\b(ERROR|WARNING)\b")


def analyze_logs(entries: list, now_ns: int) -> dict:
    """Compare the last WINDOW_MINUTES with the same length of time before it.

    entries: (timestamp in ns, service, line) from the last 2 * WINDOW_MINUTES.
    """
    split = now_ns - WINDOW_MINUTES * 60 * 10**9
    counts = {"recent": Counter(), "before": Counter()}
    groups, examples = Counter(), {}
    for timestamp, service, line in sorted(entries, reverse=True):
        match = LEVEL.search(line)
        if not match:
            continue
        level = match.group(1)
        recent = timestamp > split
        counts["recent" if recent else "before"][level] += 1
        if recent:
            # Lines that differ only in their numbers count as the same message.
            key = (level, service, re.sub(r"\d+", "#", line.strip()))
            groups[key] += 1
            examples.setdefault(key, line.strip())

    # Errors first, then the most frequent.
    ranked = sorted(groups.items(), key=lambda item: (item[0][0] != "ERROR", -item[1]))
    return {
        "window_minutes": WINDOW_MINUTES,
        "errors": counts["recent"]["ERROR"],
        "warnings": counts["recent"]["WARNING"],
        # Loki returns the newest lines first, so a full result may lack the older ones.
        "errors_before": None if len(entries) >= MAX_LOG_LINES else counts["before"]["ERROR"],
        "top_messages": [
            {"service": key[1], "level": key[0], "count": count, "example": examples[key]}
            for key, count in ranked[:TOP_MESSAGES]
        ],
    }


def describe_change(errors: int, before: int | None) -> str:
    if before is None:
        return "too many log lines to compare with the period before"
    if errors - before >= MIN_CHANGE and errors >= 2 * before:
        return f"up from {before} in the {WINDOW_MINUTES} minutes before that"
    if before - errors >= MIN_CHANGE and before >= 2 * errors:
        return f"down from {before} in the {WINDOW_MINUTES} minutes before that"
    return f"similar to the {WINDOW_MINUTES} minutes before that ({before})"


def write_summary(value: float, limit: float, logs: dict | None) -> str:
    text = f"CPU was {value:.1f}%, above the limit of {limit:.1f}%."
    if logs is None:
        return f"{text} Logs were unavailable, so they were not checked."

    errors, warnings = logs["errors"], logs["warnings"]
    text += (
        f" Application logs from the last {WINDOW_MINUTES} minutes: errors {errors},"
        f" warnings {warnings}. Errors were {describe_change(errors, logs['errors_before'])}."
    )
    if logs["top_messages"]:
        top = logs["top_messages"][0]
        text += f" Main message: \"{top['example']}\" from {top['service']} (count {top['count']})."
    return text
