"""
Import every module of the integration; fail if Home Assistant reports one.

The test suite checks the same, but it needs a test plugin released for that
Home Assistant. This needs Home Assistant alone, so the look at the next
release can always run it (.github/workflows/ha-next.yml).

    python .github/scripts/import_check.py
"""

from __future__ import annotations

from pathlib import Path
import sys
import warnings

# Run as a file, Python puts this folder on the path, not the repository root
# the tests package and the integration are imported from.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

# Importing the tests package installs the check (tests/__init__.py).
from tests.deprecations import INTEGRATION, REPORTS, import_every_module


def main() -> int:
    """Exit 1 when Home Assistant reported anything while importing."""
    for category in (DeprecationWarning, PendingDeprecationWarning):
        warnings.filterwarnings(
            "error", category=category, module=rf"custom_components\.{INTEGRATION}"
        )
    import_every_module()
    reported = [record.getMessage() for record in REPORTS.take()]
    for message in reported:
        print(message, file=sys.stderr)
    return 1 if reported else 0


if __name__ == "__main__":
    sys.exit(main())
