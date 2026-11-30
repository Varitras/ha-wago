"""
The test plugin's helpers, from whichever test plugin is installed.

pytest-homeassistant-custom-component ended with Home Assistant 2026.10;
Home Assistant's own pytest-homeassistant follows it. While the gating suite
still runs on the old one, the look at newer releases
(.github/workflows/ha-next.yml) runs on the new one, and the two are never
installed together. Without this, a test guarded by
`pytest.importorskip("pytest_homeassistant_custom_component.common")` is
skipped there and the run is green without saying anything. Not imported by
conftest.py: a nested pytest run loads that before the test plugin.
"""

try:
    from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
except ImportError:
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )

__all__ = ["MockConfigEntry", "async_fire_time_changed"]
