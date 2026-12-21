# Local publisher (self-hosted gh-pages feed)

This directory is a self-hosted replacement for the
`.github/workflows/refresh.yml` GitHub Actions pipeline. Instead of running the
Playwright/Chromium collector on a paid Actions runner every 10 minutes, the
collector runs locally in Docker and only force-pushes the resulting
`kyiv-region.json` to the `gh-pages` branch. GitHub Pages keeps serving the
feed at the same public URL, so no consumer changes are needed.

## How it works

```
DTEK (Cloudflare-protected) -> Playwright/Chromium (local container)
    -> outage_feed -> data/kyiv-region.json
    -> git push --force origin gh-pages
    -> GitHub Pages (unchanged URL)
```

## Prerequisites

- Docker with Compose v2.
- A GitHub fine-grained personal access token with **Contents: Read and write**
  scoped to `shaposhnikoff/kyiv-region-outages`.
- `DTEK_SCHEDULE_URL` and `TELEGRAM_SCHEDULE_URL` from the repository Actions
  variables (`Settings -> Secrets and variables -> Actions -> Variables`).

## Setup

1. Create the environment file from the template:

   ```sh
   cp .env.example .env
   ```

2. Fill in `.env`. Only `DTEK_SCHEDULE_URL`, `TELEGRAM_SCHEDULE_URL` and
   `GITHUB_TOKEN` are required; the rest have defaults baked into the image.

3. One-time GitHub setting: enable Pages from the `gh-pages` branch
   (`Settings -> Pages -> Build and deployment -> Source -> Deploy from a
   branch`, branch `gh-pages`, folder `/ (root)`). The branch appears after
   the first successful push, so run the container once before (or after) this
   step; either order works.

4. Build and start:

   ```sh
   docker compose up -d --build
   ```

## Verify

```sh
docker compose logs -f
```

Expected, roughly every 10 minutes:

```text
Publishing to shaposhnikoff/kyiv-region-outages every 600s
Validated DTEK schedule for ...
Published feed at 2026-12-21T...Z
```

Then open
<https://shaposhnikoff.github.io/kyiv-region-outages/data/kyiv-region.json>
and confirm `lastUpdated` is fresh.

## Stop

```sh
docker compose down
```

## Configuration

| Variable | Required | Default |
| --- | --- | --- |
| `DTEK_SCHEDULE_URL` | yes | — |
| `TELEGRAM_SCHEDULE_URL` | yes | — |
| `GITHUB_TOKEN` | yes | — |
| `GITHUB_REPOSITORY` | no | `shaposhnikoff/kyiv-region-outages` |
| `PUBLISHED_SCHEDULE_URL` | no | Pages feed URL |
| `REFRESH_INTERVAL` | no | `600` |
| `SCHEDULE_OUTPUT` | no | `/data/kyiv-region.json` |

The `gh-pages` branch is force-pushed with a single orphan commit each run, so
its history never grows.
