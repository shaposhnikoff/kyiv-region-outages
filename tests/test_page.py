"""Browser tests of the schedule page, served from a routed fake origin (offline)."""

import copy
import json
import os
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Browser, BrowserContext, Page, Route, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
SEED = ROOT / "seed" / "kyiv-region.json"

BASE = "https://pages.test/kyiv-region-outages/"
T = 1796335200
NOW = "2026-12-04T10:00:00+02:00"
NEXT_DAY_NOW = "2026-12-05T10:00:00+02:00"
AFTER_MIDNIGHT_NOW = "2026-12-04T22:30:00Z"

GROUPS = [f"GPV{n}.{m}" for n in range(1, 7) for m in (1, 2)]
LABELS = {"on": "світло є", "off": "світла немає", "maybe": "можливе відключення"}
CONTENT_TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
}
HALF_HOURS = {
    "yes": ["on", "on"],
    "no": ["off", "off"],
    "first": ["off", "on"],
    "second": ["on", "off"],
    "maybe": ["maybe", "maybe"],
    "mfirst": ["maybe", "on"],
    "msecond": ["on", "maybe"],
}
SEVEN_VALUES = list(HALF_HOURS)

READY = "body[data-state=ready]"
READY_OR_ERROR = "body[data-state=ready], body[data-state=error]"

Feed = dict[str, Any]


@dataclass
class Loaded:
    page: Page
    external: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def state(self) -> str | None:
        return self.page.evaluate("document.body.dataset.state")

    def assert_clean(self) -> None:
        assert self.external == []
        assert self.errors == []


def seed_feed() -> Feed:
    return json.loads(SEED.read_text(encoding="utf-8"))


def now_ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)


def with_two_days(feed: Feed) -> Feed:
    data = feed["fact"]["data"]
    data[str(T + 86400)] = copy.deepcopy(data[str(T)])
    return feed


def with_one_day(feed: Feed) -> Feed:
    data = feed["fact"]["data"]
    feed["fact"]["data"] = {str(T): data[str(T)]}
    feed["fact"]["today"] = T
    return feed


def with_seven_values(feed: Feed) -> Feed:
    group = feed["fact"]["data"][str(T)]["GPV1.1"]
    for hour, value in enumerate(SEVEN_VALUES, start=1):
        group[str(hour)] = value
    return feed


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as pw:
        try:
            instance = pw.chromium.launch()
        except Exception as exc:
            if os.environ.get("CI"):
                pytest.fail(f"Chromium failed to launch: {exc}")
            pytest.skip("run: uv run playwright install chromium")
        yield instance
        instance.close()


@pytest.fixture
def load(browser: Browser, tmp_path: Path) -> Iterator[Callable[..., Loaded]]:
    root = tmp_path / "www"
    shutil.copytree(SITE, root, dirs_exist_ok=True)
    contexts: list[BrowserContext] = []

    def serve(loaded: Loaded, route: Route) -> None:
        parts = urlsplit(route.request.url)
        url = f"{parts.scheme}://{parts.netloc}{parts.path}"
        if not url.startswith(BASE):
            loaded.external.append(route.request.url)
            route.abort()
            return
        relative = url[len(BASE) :] or "index.html"
        target = (root / relative).resolve()
        if root.resolve() not in target.parents or not target.is_file():
            route.fulfill(status=404, content_type="text/plain", body="not found")
            return
        route.fulfill(
            status=200,
            content_type=CONTENT_TYPES.get(target.suffix, "application/octet-stream"),
            body=target.read_bytes(),
        )

    def _load(
        feed: Feed | bytes | None = None,
        *,
        now: str = NOW,
        viewport: dict[str, int] | None = None,
        color_scheme: str | None = None,
        expect_error_state: bool = False,
    ) -> Loaded:
        """Open the page. None serves the seed, MISSING serves no feed file (404)."""
        payload = seed_feed() if feed is None else feed
        data_dir = root / "data"
        data_dir.mkdir(exist_ok=True)
        feed_file = data_dir / "kyiv-region.json"
        if payload is MISSING:
            feed_file.unlink(missing_ok=True)
        elif isinstance(payload, bytes):
            feed_file.write_bytes(payload)
        else:
            feed_file.write_text(json.dumps(payload), encoding="utf-8")

        options: dict[str, Any] = {}
        if viewport is not None:
            options["viewport"] = viewport
        context = browser.new_context(**options)
        contexts.append(context)
        page = context.new_page()
        loaded = Loaded(page=page)
        page.on(
            "console",
            lambda msg: (
                loaded.errors.append(msg.text)
                if msg.type == "error" and "404" not in msg.text
                else None
            ),
        )
        page.on("pageerror", lambda exc: loaded.errors.append(str(exc)))
        page.route("**/*", lambda route: serve(loaded, route))
        if color_scheme is not None:
            page.emulate_media(color_scheme=color_scheme)
        page.clock.set_fixed_time(now)
        page.goto(BASE)
        page.wait_for_selector(READY_OR_ERROR, state="attached")
        if not expect_error_state:
            assert loaded.state == "ready"
            assert loaded.errors == []
        assert loaded.external == []
        return loaded

    yield _load
    for context in contexts:
        context.close()


MISSING: Any = object()


def texts(page: Page, selector: str) -> list[str]:
    return page.locator(selector).evaluate_all("els => els.map(e => e.textContent)")


def cell_states(page: Page, group: str) -> list[str]:
    selector = f'#schedule tbody tr[data-group="{group}"] td'
    return page.locator(selector).evaluate_all("els => els.map(e => e.dataset.state)")


def call_schedule(page: Page, name: str, *args: Any) -> Any:
    script = """async ([name, args]) => {
        const m = await import(new URL('schedule.js', document.baseURI).href);
        return m[name](...args);
    }"""
    return page.evaluate(script, [name, list(args)])


def test_page_when_seed_loaded_at_now_renders_full_table(load: Callable[..., Loaded]) -> None:
    loaded = load()
    page = loaded.page
    rows = page.locator("#schedule tbody tr")
    assert rows.count() == 12
    assert rows.evaluate_all("els => els.map(e => e.dataset.group)") == GROUPS
    cells_per_row = rows.evaluate_all("els => els.map(e => e.querySelectorAll('td').length)")
    assert cells_per_row == [48] * 12
    assert texts(page, '#schedule thead th[colspan="2"]') == [f"{h:02d}" for h in range(24)]
    assert page.locator("#schedule thead th").count() == 25
    assert page.locator("#date").text_content() == "04.12.2026"
    assert page.locator("#update").text_content() == "03.12.2026 22:29"
    assert page.locator("#note").is_hidden()
    assert page.locator("#day").is_hidden()
    assert page.locator("#status").is_hidden()
    assert page.locator("#schedule").is_visible()
    loaded.assert_clean()


def test_page_when_hours_use_all_seven_values_maps_half_hour_cells(
    load: Callable[..., Loaded],
) -> None:
    page = load(with_seven_values(seed_feed())).page
    states = cell_states(page, "GPV1.1")
    assert states[:14] == [
        "on", "on", "off", "off", "off", "on", "on",
        "off", "maybe", "maybe", "maybe", "on", "on", "maybe",
    ]  # fmt: skip
    cells = page.locator('#schedule tbody tr[data-group="GPV1.1"] td')
    assert cells.nth(0).get_attribute("title") == "Черга 1.1, 00:00-00:30: світло є"
    last_state = states[47]
    assert cells.nth(47).get_attribute("title") == ("Черга 1.1, 23:30-24:00: " + LABELS[last_state])
    assert page.locator('#schedule tbody tr[data-group="GPV1.1"] th').text_content() == "1.1"
    sr_texts = texts(page, '#schedule tbody tr[data-group="GPV1.1"] td .sr')
    assert sr_texts == [LABELS[s] for s in states]
    assert page.locator("#schedule caption").text_content() == "Графік на 04.12.2026"


def test_page_when_feed_has_two_days_selects_kyiv_today(load: Callable[..., Loaded]) -> None:
    feed = with_two_days(seed_feed())
    page = load(feed, now=NOW).page
    assert page.locator("#day").is_visible()
    assert texts(page, "#day option") == ["04.12.2026", "05.12.2026"]
    values = page.locator("#day option").evaluate_all("els => els.map(e => e.value)")
    assert values == [str(T), str(T + 86400)]
    assert page.locator("#day").input_value() == str(T)
    assert page.locator("#note").is_hidden()


def test_page_when_kyiv_date_is_next_day_selects_second_day(load: Callable[..., Loaded]) -> None:
    page = load(with_two_days(seed_feed()), now=NEXT_DAY_NOW).page
    assert page.locator("#day").input_value() == str(T + 86400)
    assert page.locator("#date").text_content() == "05.12.2026"
    assert page.locator("#note").is_hidden()


def test_page_when_day_selected_redraws_date_and_caption(load: Callable[..., Loaded]) -> None:
    page = load(with_two_days(seed_feed()), now=NOW).page
    assert page.locator("#date").text_content() == "04.12.2026"
    page.select_option("#day", str(T + 86400))
    assert page.locator("#date").text_content() == "05.12.2026"
    assert page.locator("#schedule caption").text_content() == "Графік на 05.12.2026"
    assert page.locator("#note").is_hidden()
    assert page.locator("#schedule tbody tr").count() == 12


def test_page_when_no_day_matches_kyiv_today_shows_note(load: Callable[..., Loaded]) -> None:
    loaded = load(with_one_day(seed_feed()), now=AFTER_MIDNIGHT_NOW)
    page = loaded.page
    assert page.locator("#note").is_visible()
    assert "04.12.2026" in (page.locator("#note").text_content() or "")
    assert page.locator("#date").text_content() == "04.12.2026"
    assert page.locator("#day").is_hidden()
    loaded.assert_clean()


def mutate_missing_group(feed: Feed) -> Feed:
    del feed["fact"]["data"][str(T)]["GPV6.2"]
    return feed


def mutate_extra_group(feed: Feed) -> Feed:
    day = feed["fact"]["data"][str(T)]
    day["GPV7.1"] = copy.deepcopy(day["GPV1.1"])
    return feed


def mutate_missing_slot(feed: Feed) -> Feed:
    del feed["fact"]["data"][str(T)]["GPV1.1"]["24"]
    return feed


def mutate_html_slot(feed: Feed) -> Feed:
    feed["fact"]["data"][str(T)]["GPV1.1"]["3"] = "<b>x</b>"
    return feed


def mutate_today_not_in_data(feed: Feed) -> Feed:
    feed["fact"]["today"] = T + 1
    return feed


def mutate_html_update(feed: Feed) -> Feed:
    feed["fact"]["update"] = "<img src=x>"
    return feed


def mutate_region(feed: Feed) -> Feed:
    feed["regionId"] = "lviv-region"
    return feed


ERROR_FEEDS = [
    pytest.param(MISSING, id="feed-404"),
    pytest.param(b"not json", id="not-json"),
    pytest.param(mutate_missing_group, id="group-missing"),
    pytest.param(mutate_extra_group, id="group-extra"),
    pytest.param(mutate_missing_slot, id="slot-missing"),
    pytest.param(mutate_html_slot, id="slot-html-value"),
    pytest.param(mutate_today_not_in_data, id="today-not-in-data"),
    pytest.param(mutate_html_update, id="update-html"),
    pytest.param(mutate_region, id="wrong-region"),
]


@pytest.mark.parametrize("source", ERROR_FEEDS)
def test_page_when_feed_is_invalid_shows_error_state_only(
    load: Callable[..., Loaded], source: Any
) -> None:
    feed = source(seed_feed()) if callable(source) else source
    loaded = load(feed, expect_error_state=True)
    page = loaded.page
    assert loaded.state == "error"
    status = page.locator("#status")
    assert status.is_visible()
    text = (status.text_content() or "").strip()
    assert text.startswith("Помилка: не вдалося завантажити графік (")
    assert page.locator("#schedule").is_hidden()
    assert page.locator("#day").is_hidden()
    assert page.locator("#schedule tbody tr").count() == 0
    assert page.locator("#status b").count() == 0
    assert page.locator("img").count() == 0
    assert loaded.external == []


@pytest.mark.parametrize("value", SEVEN_VALUES)
def test_schedule_js_when_all_hours_share_value_returns_48_half_hours(
    load: Callable[..., Loaded], value: str
) -> None:
    page = load().page
    slots = {str(h): value for h in range(1, 25)}
    assert call_schedule(page, "halfHourStates", slots) == HALF_HOURS[value] * 24


def test_schedule_js_when_epoch_is_kyiv_midnight_formats_kyiv_dates(
    load: Callable[..., Loaded],
) -> None:
    page = load().page
    assert call_schedule(page, "kyivDate", T) == "2026-12-04"
    assert call_schedule(page, "kyivDate", T - 1) == "2026-12-03"
    assert call_schedule(page, "formatDate", T) == "04.12.2026"


@pytest.mark.parametrize(
    ("days", "now", "expected"),
    [
        ([T, T + 86400], NOW, {"key": str(T), "isToday": True}),
        ([T, T + 86400], NEXT_DAY_NOW, {"key": str(T + 86400), "isToday": True}),
        ([T], AFTER_MIDNIGHT_NOW, {"key": str(T), "isToday": False}),
    ],
    ids=["first-day", "second-day", "no-match"],
)
def test_schedule_js_when_choosing_day_follows_kyiv_date(
    load: Callable[..., Loaded], days: list[int], now: str, expected: dict[str, Any]
) -> None:
    page = load().page
    fact = {"today": T, "data": {str(d): {} for d in days}}
    assert call_schedule(page, "chooseDay", fact, now_ms(now)) == expected


def test_page_when_viewport_is_narrow_scrolls_only_the_table(load: Callable[..., Loaded]) -> None:
    page = load(viewport={"width": 390, "height": 844}).page
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    metrics = page.eval_on_selector(".scroll", "el => [el.scrollWidth, el.clientWidth]")
    assert metrics[0] > metrics[1]


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_page_when_color_scheme_changes_cells_keep_colors_and_borders(
    load: Callable[..., Loaded], scheme: str
) -> None:
    page = load(with_seven_values(seed_feed()), color_scheme=scheme).page
    expected_background = {
        "on": "rgb(255, 255, 255)",
        "off": "rgb(0, 0, 0)",
        "maybe": "rgb(160, 160, 160)",
    }
    script = """el => {
        const s = getComputedStyle(el);
        return [s.backgroundColor, s.borderTopWidth, s.borderTopColor];
    }"""
    for state, background in expected_background.items():
        for selector in (
            f"#schedule tbody td.cell[data-state={state}]",
            f"#legend .cell[data-state={state}]",
        ):
            assert page.locator(selector).count() > 0, selector
            assert page.eval_on_selector(selector, script) == [
                background,
                "1px",
                "rgb(128, 128, 128)",
            ], selector
