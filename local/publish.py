"""Run the outage collector locally and force-publish the feed to gh-pages.

Self-hosted replacement for ``.github/workflows/refresh.yml``: the
Playwright/Chromium collector runs here (free, on your own hardware) and only
the resulting ``kyiv-region.json`` is pushed to the ``gh-pages`` branch, which
GitHub Pages serves at the same public URL. Consumers need no changes.
"""

import argparse
import base64
import os
import shutil
import subprocess
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"

DEFAULT_REPOSITORY = "shaposhnikoff/kyiv-region-outages"
DEFAULT_INTERVAL = 600
DEFAULT_OUTPUT = "data/kyiv-region.json"


def fetch(output: Path) -> None:
    """Run the collector, which writes a validated feed to ``output``."""
    env = {**os.environ, "SCHEDULE_OUTPUT": str(output)}
    completed = subprocess.run(
        ["python", "-m", "outage_feed"],
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    if completed.stdout:
        print(completed.stdout, end="", flush=True)


def assemble(output: Path, work: Path) -> None:
    """Copy the schedule page and the fresh feed into a Pages-shaped directory."""
    shutil.copytree(SITE, work, dirs_exist_ok=True)
    data_dir = work / "data"
    data_dir.mkdir(exist_ok=True)
    shutil.copy2(output, data_dir / "kyiv-region.json")


def git(args: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    """Run git quietly, raising on failure with stderr preserved."""
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )


def push(output: Path, repository: str, token: str) -> None:
    """Force-push a single orphan commit with site and feed to ``gh-pages``."""
    with tempfile.TemporaryDirectory(prefix="gh-pages-") as tmp:
        work = Path(tmp)
        assemble(output, work)
        git(["init", "-q"], work)
        git(["config", "user.name", os.environ.get("GIT_USER_NAME", "outage-feed")], work)
        git(
            ["config", "user.email", os.environ.get("GIT_USER_EMAIL", "outage-feed@localhost")],
            work,
        )
        git(["add", "-A"], work)
        git(["commit", "-q", "--allow-empty", "-m", "Refresh outage feed"], work)

        auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        push_env = {
            **os.environ,
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "http.https://github.com/.extraHeader",
            "GIT_CONFIG_VALUE_0": f"AUTHORIZATION: basic {auth}",
        }
        git(
            ["push", "-q", "--force", f"https://github.com/{repository}.git", "HEAD:gh-pages"],
            work,
            push_env,
        )


def main() -> None:
    """Publish on a loop until stopped."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interval",
        type=int,
        default=int(os.environ.get("REFRESH_INTERVAL", DEFAULT_INTERVAL)),
    )
    parser.add_argument(
        "--output",
        default=os.environ.get("SCHEDULE_OUTPUT", DEFAULT_OUTPUT),
    )
    args = parser.parse_args()

    repository = os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPOSITORY)
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        raise ValueError("GITHUB_TOKEN is required to publish the feed")

    output = Path(args.output)
    print(f"Publishing to {repository} every {args.interval}s", flush=True)
    while True:
        try:
            fetch(output)
            push(output, repository, token)
            print(f"Published feed at {datetime.now(UTC).isoformat()}", flush=True)
        except subprocess.CalledProcessError as error:
            detail = (error.stderr or "").strip().splitlines()
            print(f"Publish failed: {detail[-1] if detail else error}", flush=True)
        except Exception as error:  # noqa: BLE001 - keep the last published feed
            print(f"Publish failed: {str(error).splitlines()[0]}", flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
