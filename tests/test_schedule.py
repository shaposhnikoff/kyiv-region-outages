"""Exercise the operator parser, Telegram fallback, and publication policy."""

import json
from copy import deepcopy
from datetime import datetime, timedelta

import pytest

from outage_feed.__main__ import SEED
from outage_feed.schedule import parse_dtek, should_publish
from outage_feed.telegram import parse_telegram

SEED_SCHEDULE = json.loads(SEED.read_text())
NOW = datetime.fromisoformat("2026-12-03T22:30:00Z")


def dtek_html(fact: dict) -> str:
    """Wrap a fact schedule and the seed template in representative HTML."""
    return f"""
      <div class="m-attention__text">
        <p>Test <strong>notice</strong>.</p><p>Another line.</p>
      </div>
      <script>
        DisconSchedule.fact = {json.dumps(fact, indent=2)};
        DisconSchedule.preset = {json.dumps(SEED_SCHEDULE["preset"])};
      </script>
    """


def telegram_html(groups: str) -> str:
    """Wrap fallback intervals in a dated Telegram message."""
    return f"""
      <meta property="og:title" content="Київська область">
      <div data-post="regional/123">
        <time datetime="2026-12-03T20:35:09Z"></time>
        <div class="js-message_reply_text">Unrelated older schedule</div>
        <div class="js-message_text">
          Графік відключення світла на завтра.<br>04.12.2026<br>{groups}
        </div>
      </div>
    """


def test_dtek_schedule() -> None:
    """Extract both objects and preserve the notice text."""
    result = parse_dtek(dtek_html(SEED_SCHEDULE["fact"]), NOW)
    assert result["fact"] == SEED_SCHEDULE["fact"]
    assert result["preset"] == SEED_SCHEDULE["preset"]
    assert result["attention"]["text"] == "Test notice.\nAnother line."
    assert result["lastUpdated"] == "2026-12-03T22:30:00.000Z"
    with pytest.raises(ValueError, match="current Kyiv"):
        parse_dtek(dtek_html(SEED_SCHEDULE["fact"]), NOW + timedelta(days=1))


def test_reject_incomplete_dtek() -> None:
    """Reject challenge pages and missing or unrecognized slots."""
    with pytest.raises(ValueError, match="Missing a complete"):
        parse_dtek("<html>Unavailable</html>", NOW)
    fact = deepcopy(SEED_SCHEDULE["fact"])
    del fact["data"][str(fact["today"])]["GPV4.1"]["24"]
    with pytest.raises(ValueError, match="Invalid hourly slots"):
        parse_dtek(dtek_html(fact), NOW)


def test_telegram_schedule() -> None:
    """Map half-hours and guard the operator's same-day and next-day version."""
    preset = SEED_SCHEDULE["preset"]
    rows = [
        f"Підгрупа {group[3:]} відключення:<br>з 01:30 до 05:00<br>з 22:30 до 24:00<br>"
        for group in preset["sch_names"]
    ]
    fallback = parse_telegram(telegram_html("".join(rows)), NOW, preset, "regional")
    assert fallback["meta"]["source"] == "telegram"
    assert fallback["meta"]["messageId"] == "123"
    slots = fallback["fact"]["data"][str(fallback["fact"]["today"])]["GPV4.1"]
    assert [slots[hour] for hour in ("1", "2", "3", "23", "24")] == [
        "yes",
        "second",
        "no",
        "second",
        "no",
    ]
    with pytest.raises(ValueError, match="12 groups"):
        parse_telegram(telegram_html("".join(rows[1:])), NOW, preset, "regional")
    with pytest.raises(ValueError, match="conflicts"):
        should_publish(fallback, SEED_SCHEDULE)
    yesterday = deepcopy(SEED_SCHEDULE)
    prior_day = yesterday["fact"]["today"] - 86_400
    yesterday["fact"]["data"][str(prior_day)] = deepcopy(
        yesterday["fact"]["data"][str(yesterday["fact"]["today"])]
    )
    yesterday["fact"]["today"] = prior_day
    yesterday["lastUpdated"] = "2026-12-03T21:45:00Z"
    with pytest.raises(ValueError, match="conflicts"):
        should_publish(fallback, yesterday)
    official = parse_dtek(dtek_html(SEED_SCHEDULE["fact"]), NOW + timedelta(minutes=1))
    assert should_publish(official, fallback)


def test_refresh_policy() -> None:
    """Renew unchanged operator data after 30 minutes and reject rollbacks."""
    html = dtek_html(SEED_SCHEDULE["fact"])
    initial = parse_dtek(html, NOW)
    soon = parse_dtek(html, NOW + timedelta(minutes=1))
    just_below = parse_dtek(html, NOW + timedelta(minutes=29, seconds=59))
    later = parse_dtek(html, NOW + timedelta(minutes=30))
    assert not should_publish(soon, initial)
    assert not should_publish(just_below, initial)
    assert should_publish(later, initial)
    with pytest.raises(ValueError, match="roll back"):
        should_publish(initial, soon)
