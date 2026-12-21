"""Pick the test plugin release a CI job installs.

The "current" job wants the newest Home Assistant release users can be
running. Home Assistant's own test plugin, pytest-homeassistant, carries the
version of the release it pins (2026.11.3 installs homeassistant==2026.11.3),
so the newest FINAL plugin release is that Home Assistant. It is pinned
exactly: a floor lets pip settle on an older release without a word when the
newest one clashes with something, an unpinned name can pick a beta, and
releases 0.1.x of the same name are an unrelated project from 2020.

Whether a plugin release comes out at all for the newest Home Assistant is
checked by the weekly .github/workflows/ha-next.yml, not here: a job that
blocks merges should not go red in the hours between a Home Assistant release
and its plugin.

A literal requirement (the pinned minimum-version entry of the matrix) is
passed through untouched.

Usage:
    python resolve_test_plugin.py latest-stable-ha  ->  TEST_PLUGIN_SPEC=pytest-homeassistant[bluetooth]==2026.11.3
    python resolve_test_plugin.py 'pkg==0.13.363'   ->  TEST_PLUGIN_SPEC=pkg==0.13.363
"""

from __future__ import annotations

import json
import re
import sys
import urllib.request

PACKAGE = "pytest-homeassistant"
SENTINEL = "latest-stable-ha"
# A final Home Assistant release: year.month.patch, no beta suffix. The year
# keeps the unrelated 0.1.x releases out.
FINAL_RELEASE = re.compile(r"(\d{4})\.(\d+)\.(\d+)")


def _usable(files: list[dict]) -> bool:
    return bool(files) and not all(file.get("yanked") for file in files)


def newest_final(releases: dict[str, list[dict]]) -> str:
    """The highest final release that has files and is not yanked."""
    finals = {
        tuple(int(part) for part in match.groups()): version
        for version, files in releases.items()
        if (match := FINAL_RELEASE.fullmatch(version)) and _usable(files)
    }
    if not finals:
        raise SystemExit(
            f"No final {PACKAGE} release on PyPI. Refusing to guess - fix the "
            "matrix by hand."
        )
    return finals[max(finals)]


def _fetch(url: str):
    with urllib.request.urlopen(url, timeout=30) as response:
        return json.load(response)


def main(argv: list[str]) -> int:
    requested = argv[1] if len(argv) > 1 else SENTINEL
    if requested != SENTINEL:
        spec = requested
    else:
        releases = _fetch(f"https://pypi.org/pypi/{PACKAGE}/json")["releases"]
        # The bluetooth extra pins the Bluetooth stack the plugin patches at
        # startup; without it a newer habluetooth arrives unpinned and every
        # test errors in setup.
        spec = f"{PACKAGE}[bluetooth]=={newest_final(releases)}"
    # Printed as an environment assignment so the workflow can append it to
    # $GITHUB_ENV in one step. Also echoed to the log, since "which Home
    # Assistant did this run actually test?" is the first question when a
    # matrix job disagrees with a local run.
    print(f"TEST_PLUGIN_SPEC={spec}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
