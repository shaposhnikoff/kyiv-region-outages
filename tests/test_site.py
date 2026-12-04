"""Static checks of the schedule page sources and the refresh workflow (no browser)."""

import re
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
REFRESH = ROOT / ".github" / "workflows" / "refresh.yml"

EXPECTED_FILES = {"index.html", "style.css", "schedule.js", "app.js"}
EXPECTED_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'self'; base-uri 'none'; form-action 'none'"
)
REQUIRED_IDS = ["status", "day", "date", "update", "note", "legend", "schedule"]
FORBIDDEN_JS_TOKENS = [
    "innerHTML",
    "outerHTML",
    "insertAdjacentHTML",
    "document.write",
    "eval(",
    "new Function",
]
TIMER_WITH_STRING = re.compile(r"""\b(?:setTimeout|setInterval)\s*\(\s*["'`]""")
ABSOLUTE_PREFIXES = ("/", "//", "http:", "https:")


@pytest.fixture(scope="module")
def soup() -> BeautifulSoup:
    return BeautifulSoup((SITE / "index.html").read_text(encoding="utf-8"), "html.parser")


@pytest.fixture(scope="module")
def refresh_text() -> str:
    return REFRESH.read_text(encoding="utf-8")


def test_site_dir_when_listed_contains_exactly_the_four_files() -> None:
    found = {p.relative_to(SITE).as_posix() for p in SITE.rglob("*")}
    assert found == EXPECTED_FILES


def test_site_dir_when_scanned_has_no_data_folder_or_json() -> None:
    assert not (SITE / "data").exists()
    assert list(SITE.rglob("*.json")) == []


def test_index_when_parsed_has_exact_csp(soup: BeautifulSoup) -> None:
    csp = [
        m
        for m in soup.find_all("meta")
        if str(m.get("http-equiv", "")).lower() == "content-security-policy"
    ]
    assert len(csp) == 1
    assert csp[0].get("content") == EXPECTED_CSP


def test_index_when_parsed_has_single_module_script_without_text(soup: BeautifulSoup) -> None:
    scripts = soup.find_all("script")
    assert len(scripts) == 1
    script = scripts[0]
    assert script.get("type") == "module"
    assert script.get("src") == "app.js"
    assert script.get_text() == ""


def test_index_when_parsed_links_the_stylesheet(soup: BeautifulSoup) -> None:
    sheets = [
        link
        for link in soup.find_all("link")
        if "stylesheet" in [r.lower() for r in (link.get("rel") or [])]
    ]
    assert [link.get("href") for link in sheets] == ["style.css"]


def test_index_when_parsed_has_no_inline_style_or_style_attribute(soup: BeautifulSoup) -> None:
    assert soup.find_all("style") == []
    offenders = [tag.name for tag in soup.find_all(True) if "style" in tag.attrs]
    assert offenders == []


def test_index_when_parsed_has_no_event_handler_attribute(soup: BeautifulSoup) -> None:
    offenders = [
        (tag.name, attr)
        for tag in soup.find_all(True)
        for attr in tag.attrs
        if attr.lower().startswith("on")
    ]
    assert offenders == []


def test_index_when_parsed_uses_only_relative_urls(soup: BeautifulSoup) -> None:
    urls = [
        str(tag[attr]).strip().lower()
        for tag in soup.find_all(True)
        for attr in ("href", "src")
        if tag.has_attr(attr)
    ]
    assert urls, "expected at least the stylesheet and script references"
    assert [u for u in urls if u.startswith(ABSOLUTE_PREFIXES)] == []


def test_index_when_parsed_declares_ukrainian_language(soup: BeautifulSoup) -> None:
    html = soup.find("html")
    assert html is not None
    assert html.get("lang") == "uk"


@pytest.mark.parametrize("element_id", REQUIRED_IDS)
def test_index_when_parsed_contains_required_id(soup: BeautifulSoup, element_id: str) -> None:
    assert soup.find(id=element_id) is not None


@pytest.mark.parametrize("token", FORBIDDEN_JS_TOKENS)
def test_site_js_when_scanned_has_no_forbidden_token(token: str) -> None:
    for path in sorted(SITE.glob("*.js")):
        assert token not in path.read_text(encoding="utf-8"), f"{token} found in {path.name}"


def test_site_js_when_scanned_has_no_timer_with_string_argument() -> None:
    for path in sorted(SITE.glob("*.js")):
        assert not TIMER_WITH_STRING.search(path.read_text(encoding="utf-8")), path.name


@pytest.mark.parametrize("scheme", ["http://", "https://"])
def test_site_files_when_scanned_have_no_absolute_url(scheme: str) -> None:
    for path in sorted(SITE.iterdir()):
        assert scheme not in path.read_text(encoding="utf-8"), f"{scheme} found in {path.name}"


def test_refresh_when_read_stages_site_before_fetch(refresh_text: str) -> None:
    stage = refresh_text.index("cp -R site/. _site/")
    fetch = refresh_text.index("Fetch and validate the schedule")
    upload = refresh_text.index("actions/upload-pages-artifact")
    assert stage < fetch < upload


def test_refresh_when_read_keeps_permissions_unchanged(refresh_text: str) -> None:
    assert "permissions: {}" in refresh_text
    assert "contents: write" not in refresh_text
    assert "packages: read" in refresh_text
    assert "pages: write" in refresh_text
