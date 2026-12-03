"""Parse complete, dated Kyiv Oblast posts from a public Telegram timeline."""

import re
from datetime import datetime, timedelta

from bs4 import BeautifulSoup

from .schedule import GROUPS, KYIV, REVISION, Json, build_schedule, midnight, multiline_text

HEADER = re.compile(r"Підгрупа\s+(\d\.\d)\b", re.IGNORECASE)
INTERVAL = re.compile(
    r"з\s+((?:[01]\d|2[0-3]):[03]0)\s+до\s+((?:[01]\d|2[0-3]):[03]0|24:00)\s*$",
    re.IGNORECASE,
)
SLOT_TYPES = ("yes", "second", "first", "no")


def half_hour(time: str) -> int:
    """Convert an HH:MM boundary to its half-hour index."""
    hour, minute = map(int, time.split(":"))
    return hour * 2 + minute // 30


def parse_group(body: str) -> dict[str, str]:
    """Convert a complete interval list into 24 outage codes."""
    slots = [0] * 48
    intervals_found = False
    no_outages = False
    for line in body.splitlines():
        no_outages |= "без відключень" in line.casefold()
        if not re.search(r"\d{1,2}:\d{2}", line):
            continue
        interval = INTERVAL.search(line)
        if not interval:
            raise ValueError("Unrecognized Telegram outage interval")
        start, end = map(half_hour, interval.groups())
        if end <= start or any(slots[start:end]):
            raise ValueError("Overlapping or reversed Telegram interval")
        slots[start:end] = [1] * (end - start)
        intervals_found = True
    if intervals_found == no_outages:
        raise ValueError("Telegram group has an incomplete or contradictory interval list")
    return {
        str(hour + 1): SLOT_TYPES[2 * slots[hour * 2] + slots[hour * 2 + 1]] for hour in range(24)
    }


def parse_groups(text: str) -> Json:
    """Read each of the 12 expected groups exactly once."""
    chunks = HEADER.split(text)[1:]
    names = [f"GPV{group}" for group in chunks[::2]]
    if len(names) != len(GROUPS) or set(names) != GROUPS:
        raise ValueError("Telegram post does not contain all 12 groups")
    return {group: parse_group(body) for group, body in zip(names, chunks[1::2], strict=True)}


def parse_telegram(html: str, now: datetime, preset: Json, channel: str) -> Json:
    """Read the newest dated schedule from the configured regional channel."""
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one('meta[property="og:title"]')
    if title is None or "київська область" not in str(title.get("content", "")).casefold():
        raise ValueError("Telegram page is not identified as Kyiv Oblast")
    date = now.astimezone(KYIV).strftime("%d.%m.%Y")
    for message in reversed(soup.select("[data-post]")):
        source, _, message_id = str(message["data-post"]).partition("/")
        body = message.select_one(".js-message_text")
        if source != channel or not message_id.isdecimal() or body is None:
            continue
        text = multiline_text(body)
        if "графік відключення світла" not in text.casefold() or date not in text:
            continue
        time = message.select_one("time[datetime]")
        if time is None:
            raise ValueError("Missing Telegram message timestamp")
        sent = datetime.fromisoformat(str(time["datetime"]))
        if not -timedelta(minutes=5) <= now - sent <= timedelta(hours=48):
            raise ValueError("Invalid or stale Telegram message timestamp")
        today = midnight(now)
        fact = {
            "data": {str(today): parse_groups(text)},
            "today": today,
            "update": sent.astimezone(KYIV).strftime(REVISION),
        }
        return build_schedule(fact, preset, now, message_id=message_id)
    raise ValueError("No dated Telegram schedule is available for the current Kyiv day")
