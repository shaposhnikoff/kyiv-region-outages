# Self-hosted publisher: runs the collector and force-pushes the feed to gh-pages.
FROM ghcr.io/astral-sh/uv:0.13.6 AS uv

FROM debian:bookworm-slim

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PYTHON_PREFERENCE=only-managed \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    PATH=/opt/venv/bin:$PATH \
    SCHEDULE_OUTPUT=/data/kyiv-region.json \
    REFRESH_INTERVAL=600 \
    GITHUB_REPOSITORY=shaposhnikoff/kyiv-region-outages \
    PUBLISHED_SCHEDULE_URL=https://shaposhnikoff.github.io/kyiv-region-outages/data/kyiv-region.json

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libatomic1 git \
    && rm -rf /var/lib/apt/lists/*

COPY --from=uv /uv /usr/local/bin/uv

WORKDIR /build
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project \
    && playwright install --with-deps --only-shell chromium \
    && rm -rf /var/lib/apt/lists/* /root/.cache /build

WORKDIR /app
COPY outage_feed ./outage_feed
COPY seed ./seed
COPY site ./site
COPY local/publish.py ./local/publish.py

ENTRYPOINT ["python", "/app/local/publish.py"]
