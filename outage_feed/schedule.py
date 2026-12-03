"""Parse operator data and compare validated schedule revisions."""

import hashlib
import json
import re
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, Tag

Json = dict[str, Any]
KYIV = ZoneInfo("Europe/Kyiv")
GROUPS = {f"GPV{group}.{subgroup}" for group in range(1, 7) for subgroup in (1, 2)}
HOURS = {str(hour) for hour in range(1, 25)}
STATES = {"yes", "no", "first", "second", "maybe", "mfirst", "msecond"}
REVISION = "%d.%m.%Y %H:%M"


def sha256(text: str) -> str:
    """Hash the UTF-8 representation used for schedule metadata."""
    return hashlib.sha256(text.encode()).hexdigest()


def midnight(now: datetime) -> int:
    """Return Unix seconds at the start of the current Kyiv calendar day."""
    return int(datetime.combine(now.astimezone(KYIV).date(), time.min, KYIV).timestamp())


def validate_fact(fact: Json, now: datetime) -> None:
    """Require the current Kyiv day and a complete set of groups and hours."""
    datetime.strptime(fact["update"], REVISION)
    dates = fact["data"]
    if fact["today"] != midnight(now) or str(fact["today"]) not in dates:
        raise ValueError("The schedule does not contain the current Kyiv calendar day")
    for key, day in dates.items():
        if not re.fullmatch(r"[0-9]{10}", key):
            raise ValueError(f"Invalid Kyiv calendar key: {key}")
        instant = datetime.fromtimestamp(int(key), KYIV)
        if instant.time() != time.min:
            raise ValueError(f"Invalid Kyiv calendar key: {key}")
        if not isinstance(day, dict) or set(day) != GROUPS:
            raise ValueError(f"Incomplete group set for {key}")
        for group, slots in day.items():
            if (
                not isinstance(slots, dict)
                or set(slots) != HOURS
                or any(
                    not isinstance(value, str) or value not in STATES for value in slots.values()
                )
            ):
                raise ValueError(f"Invalid hourly slots for {group} on {key}")


def build_schedule(
    fact: Json,
    preset: Json,
    now: datetime,
    *,
    text: str = "",
    content_hash: str | None = None,
    attempt: int = 1,
    message_id: str | None = None,
) -> Json:
    """Create the outage-data-ua-compatible envelope."""
    validate_fact(fact, now)
    required = {"data", "sch_names", "time_zone", "time_type"}
    if not required <= preset.keys() or not GROUPS <= preset["sch_names"].keys():
        raise ValueError("Incomplete DTEK weekly template")
    timestamp = now.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if content_hash is None:
        content_hash = sha256(
            f"{json.dumps(fact, sort_keys=True)}|{json.dumps(preset, sort_keys=True)}"
        )
    meta = {"schemaVersion": "1.0.0", "contentHash": content_hash, "attentionHash": sha256(text)}
    if message_id is not None:
        meta.update(source="telegram", messageId=message_id)
    return {
        "regionId": "kyiv-region",
        "lastUpdated": timestamp,
        "fact": fact,
        "preset": preset,
        "regionAffiliation": "Київська обл.",
        "attention": {"text": text},
        "lastUpdateStatus": {
            "status": "parsed",
            "ok": True,
            "code": 200,
            "message": None,
            "at": timestamp,
            "attempt": attempt,
        },
        "meta": meta,
    }


def multiline_text(element: Tag) -> str:
    """Keep visible line breaks without adding spaces around inline elements."""
    for line_break in element.find_all("br"):
        line_break.replace_with("\n")
    for paragraph in element.find_all("p"):
        paragraph.append("\n")
    return "\n".join(line for value in element.get_text().splitlines() if (line := value.strip()))


def read_assignment(scripts: list[str], field: str) -> tuple[Json, str]:
    """Decode the embedded JSON assignment without executing its script."""
    marker = re.compile(rf"(?:^|[;\n])\s*DisconSchedule\.{field}\s*=\s*(?=\{{)")
    for script in scripts:
        if match := marker.search(script):
            obj, end = json.JSONDecoder().raw_decode(script, match.end())
            if isinstance(obj, dict):
                return obj, script[match.end() : end]
    raise ValueError(f"Missing a complete DisconSchedule.{field} assignment")


def parse_dtek(html: str, now: datetime, attempt: int = 1) -> Json:
    """Read the daily schedule, weekly template, and notice from DTEK HTML."""
    soup = BeautifulSoup(html, "html.parser")
    scripts = [str(script.string) for script in soup.find_all("script") if script.string]
    fact, raw_fact = read_assignment(scripts, "fact")
    preset, raw_preset = read_assignment(scripts, "preset")
    notice = soup.select_one(".m-attention__text")
    return build_schedule(
        fact,
        preset,
        now,
        text=multiline_text(notice) if notice else "",
        content_hash=sha256(f"{raw_fact}|{raw_preset}"),
        attempt=attempt,
    )


def should_publish(candidate: Json, current: Json | None) -> bool:
    """Publish changes and periodic freshness, preserving verified operator data."""
    if current is None:
        return True
    age = datetime.fromisoformat(candidate["lastUpdated"]) - datetime.fromisoformat(
        current["lastUpdated"]
    )
    new_day = candidate["fact"]["today"]
    current_day = current["fact"]["today"]
    if age <= timedelta(0) or new_day < current_day:
        raise ValueError("Candidate would roll back the published schedule")
    new_telegram = candidate["meta"].get("source") == "telegram"
    current_telegram = current["meta"].get("source") == "telegram"
    published_day = current["fact"]["data"].get(str(new_day))
    if new_telegram and not current_telegram and published_day is not None:
        if candidate["fact"]["data"][str(new_day)] != published_day:
            raise ValueError("Telegram conflicts with the published DTEK schedule")
        return new_day != current_day
    if new_day == current_day:
        if current_telegram and not new_telegram:
            return True
        revision = datetime.strptime(candidate["fact"]["update"], REVISION)
        previous = datetime.strptime(current["fact"]["update"], REVISION)
        if revision < previous:
            raise ValueError("Candidate would roll back the published revision")
    return age >= timedelta(minutes=30) or any(
        candidate["meta"][key] != current["meta"][key] for key in ("contentHash", "attentionHash")
    )
