# Kyiv Oblast outage feed

The public [Kyiv Oblast JSON feed](https://shaposhnikoff.github.io/kyiv-region-outages/data/kyiv-region.json) provides the 12 scheduled outage groups in the `outage-data-ua` format.

GitHub Actions requests a fresh schedule every five minutes. GitHub may delay scheduled starts. The workflow publishes changed schedules and warnings, or renews the freshness timestamp after six hours following a successful check. Only deployments create a Pages artifact, which expires after one day.

The collector reads the two embedded schedule objects from the DTEK HTML page. If the operator page is unavailable, the collector looks for a dated, complete schedule in the configured Kyiv Oblast Telegram channel. Telegram may supply a new day but cannot replace a confirmed DTEK schedule for the same day. Telegram records its publication time in `fact.update` and its message ID in `meta.messageId`. The Telegram fallback retains the latest available operator template and uses the seed snapshot until the first Pages deployment. A failed validation leaves the previous publication available with its original timestamps.

## Configuration

Set `DTEK_SCHEDULE_URL`, `TELEGRAM_SCHEDULE_URL`, and `PUBLISHED_SCHEDULE_URL` as repository Actions variables. These are read as environment variables. Enable GitHub Actions as the Pages publishing source. Use **Actions → Refresh outage feed → Run workflow** for a manual refresh.

## Local checks

```sh
npm ci
npm run lint
npm test
```

For a live refresh, export the input URL variables, run `npx playwright install chromium`, then run `npm run refresh`. The default local output is `data/kyiv-region.json`. To replay a saved operator snapshot, run `npm run refresh -- --html FILE ISO_TIMESTAMP OUTPUT`.

The checked-in seed was generated from the DTEK Kyiv Oblast schedule. This project is independently operated. The JSON describes planned outage windows.
