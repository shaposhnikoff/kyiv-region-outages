"""Collect today's schedule and prepare the next Pages deployment."""

import argparse
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .schedule import Json, parse_dtek, should_publish, validate_fact
from .telegram import parse_telegram

SEED = Path(__file__).resolve().parents[1] / "seed" / "kyiv-region.json"


def source_url(variable: str) -> str:
    """Read a required HTTPS source address from the environment."""
    url = os.environ.get(variable, "")
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
        raise ValueError(f"{variable} must contain an HTTPS URL without credentials")
    return url


def read_url(url: str) -> str:
    """Read a public UTF-8 endpoint with a bounded response size."""
    request = Request(url, headers={"User-Agent": "kyiv-region-outages/1.0"})
    with urlopen(request, timeout=15) as response:
        if not response.geturl().startswith("https://"):
            raise ValueError("Source redirected outside HTTPS")
        limit = 4 * 1024 * 1024
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("Source exceeds the response size limit")
        return body.decode()


def read_published() -> Json | None:
    """Read the current Pages data, treating an initial 404 as unpublished."""
    if not os.environ.get("PUBLISHED_SCHEDULE_URL"):
        return None
    url = source_url("PUBLISHED_SCHEDULE_URL")
    query = urlencode({"check": os.environ.get("GITHUB_RUN_ID", str(time.time_ns()))})
    try:
        current = json.loads(read_url(url + ("&" if "?" in url else "?") + query))
    except HTTPError as error:
        if error.code == 404:
            return None
        raise
    if current["regionId"] != "kyiv-region" or current["lastUpdateStatus"]["ok"] is not True:
        raise ValueError("Unexpected response from the published feed")
    validate_fact(current["fact"], datetime.fromisoformat(current["lastUpdated"]))
    return current


def fetch_dtek() -> Json:
    """Navigate to DTEK using Chromium and retry incomplete responses."""
    url = source_url("DTEK_SCHEDULE_URL")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(locale="uk-UA", timezone_id="Europe/Kyiv")
            for attempt in range(1, 4):
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                    if response is None or response.status != 200:
                        raise ValueError("The operator page did not return HTTP 200")
                    if urlsplit(response.url)[:2] != urlsplit(url)[:2]:
                        raise ValueError("The operator redirected to an unexpected origin")
                    return parse_dtek(response.text(), datetime.now(UTC), attempt)
                except (ValueError, KeyError, TypeError, PlaywrightError) as error:
                    detail = str(error).splitlines()[0].replace(url, "[configured source]")
                    print(f"Operator fetch {attempt}/3: {detail}", file=sys.stderr)
                    if attempt < 3:
                        time.sleep(2 * attempt)
        finally:
            browser.close()
    raise ValueError("No complete current schedule received from the operator")


def fetch_schedule(current: Json | None) -> Json:
    """Prefer the operator and consult Telegram after an operator failure."""
    try:
        return fetch_dtek()
    except (ValueError, PlaywrightError):
        print("Operator schedule unavailable. Checking Telegram.", file=sys.stderr)
    url = source_url("TELEGRAM_SCHEDULE_URL")
    channel = re.fullmatch(r"/s/(\w+)/?", urlsplit(url).path)
    if channel is None:
        raise ValueError("TELEGRAM_SCHEDULE_URL must be a public channel timeline")
    baseline = current if current is not None else json.loads(SEED.read_text())
    html = read_url(url)
    return parse_telegram(html, datetime.now(UTC), baseline["preset"], channel[1])


def write_schedule(destination: Path, schedule: Json) -> None:
    """Atomically write a JSON document within the Deye HMI size limit."""
    contents = (json.dumps(schedule, ensure_ascii=False, indent=2) + "\n").encode()
    if len(contents) >= 128 * 1024 - 1:
        raise ValueError("Feed exceeds the Deye HMI size limit")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(f".{os.getpid()}.tmp")
    with temporary.open("xb") as file:
        file.write(contents)
    temporary.replace(destination)
    source = schedule["meta"].get("source", "DTEK")
    print(
        f"Validated {source} schedule for {schedule['fact']['today']}: {schedule['fact']['update']} Kyiv"
    )


def main() -> None:
    """Replay saved HTML or collect and stage a live Pages candidate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--html", nargs=3, metavar=("FILE", "ISO_TIMESTAMP", "OUTPUT"))
    args = parser.parse_args()
    if args.html:
        html, timestamp, output = args.html
        snapshot_time = datetime.fromisoformat(timestamp)
        if snapshot_time.tzinfo is None:
            raise ValueError("The replay timestamp must include a timezone")
        write_schedule(Path(output), parse_dtek(Path(html).read_text(), snapshot_time))
        return
    current = read_published()
    candidate = fetch_schedule(current)
    if not should_publish(candidate, current):
        print("Published schedule remains current")
        return
    write_schedule(Path(os.environ.get("SCHEDULE_OUTPUT", "data/kyiv-region.json")), candidate)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a") as file:
            file.write("updated=true\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, URLError) as error:
        print(str(error).splitlines()[0], file=sys.stderr)
        sys.exit(1)
