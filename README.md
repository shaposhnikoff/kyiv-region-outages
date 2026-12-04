# Kyiv Oblast outage feed

[![Refresh outage feed](https://github.com/shaposhnikoff/kyiv-region-outages/actions/workflows/refresh.yml/badge.svg)](https://github.com/shaposhnikoff/kyiv-region-outages/actions/workflows/refresh.yml)
[![CI](https://github.com/shaposhnikoff/kyiv-region-outages/actions/workflows/ci.yml/badge.svg)](https://github.com/shaposhnikoff/kyiv-region-outages/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

A JSON feed and a schedule page with the planned power outage windows for Kyiv Oblast, refreshed by GitHub Actions and published on GitHub Pages.

- [Schedule page](https://shaposhnikoff.github.io/kyiv-region-outages/): draws the feed in the browser as a table of the 12 groups, using half-hour cells for each day. Each deployment copies `site/` next to the JSON feed.
- [JSON feed](https://shaposhnikoff.github.io/kyiv-region-outages/data/kyiv-region.json): the 12 scheduled outage groups in the `outage-data-ua` format.

This project is independently operated. The JSON describes planned outage windows.

## How it works

GitHub Actions requests a fresh schedule every five minutes. GitHub may delay scheduled starts. The workflow publishes changed schedules and warnings, or renews the freshness timestamp after 30 minutes following a successful check. Only deployments create a Pages artifact, which expires after one day.

The collector reads the two embedded schedule objects from the DTEK HTML page. If the operator page is unavailable, the collector looks for a dated, complete schedule in the configured Kyiv Oblast Telegram channel. Telegram may supply a new day but cannot replace a confirmed DTEK schedule for the same day. Telegram records its publication time in `fact.update` and its message ID in `meta.messageId`. The Telegram fallback retains the latest available operator template and uses the seed snapshot until the first Pages deployment. A failed validation leaves the previous publication available with its original timestamps.

The checked-in seed was generated from the DTEK Kyiv Oblast schedule.

## Feed format

The feed uses the `outage-data-ua` format with 12 groups (`GPV1.1` to `GPV6.2`). Each hourly slot holds one of `yes`, `no`, `first`, `second`, `maybe`, `mfirst` or `msecond`.

## Configuration

Set `DTEK_SCHEDULE_URL`, `TELEGRAM_SCHEDULE_URL`, and `PUBLISHED_SCHEDULE_URL` as repository Actions variables. These are read as environment variables. Enable GitHub Actions as the Pages publishing source. Use **Actions → Refresh outage feed → Run workflow** for a manual refresh.

## Local development

```sh
uv sync --locked
uv run playwright install chromium
uv run ruff check .
uv run python -m pytest
```

The page tests need Chromium from `playwright install`; they are skipped locally without it. To preview the page locally, run `mkdir -p _site/data && cp -R site/. _site/ && cp seed/kyiv-region.json _site/data/ && uv run python -m http.server -d _site`.

For a live refresh, export the input URL variables, run `uv run playwright install chromium`, then run `uv run python -m outage_feed`. The default local output is `data/kyiv-region.json`. To replay a saved operator snapshot, run `uv run python -m outage_feed --html FILE ISO_TIMESTAMP OUTPUT`.

## Security

Report vulnerabilities as described in [SECURITY.md](SECURITY.md). Third-party actions are pinned to full commit SHAs and Dependabot updates them weekly.

## License

[MIT](LICENSE)
