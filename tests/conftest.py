"""Shared pytest configuration.

Keeps every test off real hardware and fails a test during which Home
Assistant reports a deprecated use by the integration. The test plugin (the
`hass` fixture) registers itself through its entry point; naming it here
would tie the suite to one of the two plugins (tests/ha_helpers.py).
"""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock

from modbus_connection import IllegalDataAddressError
from modbus_connection.mock import MockModbusConnection
import pytest

from custom_components.wago_879.wago_879_api.device import FLOAT_DATA_TYPE
from custom_components.wago_879.wago_879_api.registers import MODULE_UNIT_ID

from .deprecations import REPORTS, assert_listening, import_every_module

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

# Where Home Assistant's modbus integration builds the connection it shares;
# the mock goes in there, so the whole path from async_get_unit down is real.
CORE_CONNECTION = "homeassistant.components.modbus.connection.ModbusConnection"


@pytest.fixture(autouse=True)
def _no_real_meter(monkeypatch):
    """Nothing in the suite may open a TCP connection to a meter.

    Global on purpose: a protection whose absence is silent belongs where every
    module gets it. A test that wants a meter asks for `mock_modbus`.
    """

    def _refuse(params, **_kwargs):
        raise AssertionError(
            "a test reached a real Modbus device - use the mock_modbus fixture"
        )

    monkeypatch.setattr(CORE_CONNECTION, _refuse)


@pytest.fixture(autouse=True)
def no_deprecation_reported() -> Iterator[None]:
    """
    Fail a test during which Home Assistant reported the integration.

    What arrived before it fails it too: a deprecated constant reports while
    the tests are collected, and the first test of a run -- or of each xdist
    worker -- is where that can still fail something. Autouse here, above
    the test modules, so pytest sets it up before their fixtures and hass:
    it outlasts Home Assistant and also sees what it reports while stopping.
    The other autouse fixtures in this file do not bring in hass, so their
    order beside this one does not matter.
    """
    REPORTS.check("before this test, outside any test")
    yield
    REPORTS.check("during this test")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call() -> Generator[None, object, object]:
    """
    Fail a test that stopped the deprecation check hearing reports.

    Checked right after the test body, while its fixtures still hold:
    caplog puts the levels back at its own teardown.
    """
    result = yield
    assert_listening()
    return result


def pytest_sessionfinish(session: pytest.Session) -> None:
    """
    Fail the run on what no test was there to see.

    Reports after the last test's own check, such as from a session
    fixture torn down with it, and deprecated constants in modules the
    selected tests never imported, or that do not import at all. A run that
    already failed is only told: its exit status says more about what went
    wrong, and nothing is imported over a collection error. Under xdist,
    only the controller's own imports count here.
    """
    would_pass = session.exitstatus in (
        pytest.ExitCode.OK,
        pytest.ExitCode.NO_TESTS_COLLECTED,
    )
    problems = []
    if would_pass:
        try:
            import_every_module()
        except Exception as error:  # noqa: BLE001 -- any import failure fails the run
            problems.append(f"importing the integration failed: {error!r}")
    problems += [record.getMessage() for record in REPORTS.take()]
    for problem in problems:
        sys.stderr.write(f"Home Assistant reported after the last test: {problem}\n")
    if problems and would_pass:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


# Where the integration sends its UDP search for modules.
MODULE_SEARCH = "custom_components.wago_879.discovery.async_browse"


@pytest.fixture(autouse=True)
def module_search(monkeypatch):
    """The modules a search finds: none, unless a test sets `return_value`.

    Global for the same reason as `_no_real_meter`: every loaded entry starts
    the background search.
    """
    search = AsyncMock(return_value=[])
    monkeypatch.setattr(MODULE_SEARCH, search)
    return search


class SharedMockModbus:
    """Stands in for the core modbus integration's connection factory.

    The hub closes the shared connection when the last entry lets go of it
    and builds a new one on the next load, so every call hands out a fresh
    in-memory connection - seeded with the same registers and failures, the
    way the real meter is still the same meter after a reload. What is
    written to the module stays written, as it does in the module's flash.
    """

    def __init__(self) -> None:
        self.params_seen: list = []
        self.connections: list[MockModbusConnection] = []
        # A meter in its standard mode, as every meter leaves the factory.
        self._raw: dict = {"holding": {0x4026: FLOAT_DATA_TYPE}}
        self._module_raw: dict = {"holding": {}}
        self._module_failure: Exception | None = None
        self._module_read_failures: list = []
        self._request_failure: Exception | None = None
        self._read_failures: list = []

    def __call__(self, params, **_kwargs) -> MockModbusConnection:
        self.params_seen.append(params)
        connection = MockModbusConnection()
        unit = connection.for_unit(1)
        unit.load_raw(self._raw)
        unit.fail_requests(self._request_failure)
        for address, error in self._read_failures:
            unit.fail_read(address, error, register_type="holding")
        module = connection.for_unit(MODULE_UNIT_ID)
        module.load_raw(self._module_raw)
        module.fail_requests(self._module_failure)
        for address, error in self._module_read_failures:
            module.fail_read(address, error, register_type="holding")
        module.on_write(self._keep_module_write)
        self.connections.append(connection)
        return connection

    @property
    def unit(self):
        """The unit of the connection currently handed out."""
        return self.connections[-1].for_unit(1)

    @property
    def connected(self) -> bool:
        return bool(self.connections) and self.connections[-1].connected

    def load_raw(self, raw: dict) -> None:
        for space, values in raw.items():
            self._raw[space].update(values)
        for connection in self.connections:
            connection.for_unit(1).load_raw(raw)

    def load_module_raw(self, raw: dict) -> None:
        """Registers of the 879-9000 module itself, on its own unit."""
        for space, values in raw.items():
            self._module_raw[space].update(values)
        for connection in self.connections:
            connection.for_unit(MODULE_UNIT_ID).load_raw(raw)

    def _keep_module_write(self, event) -> None:
        for offset, value in enumerate(event.values):
            self._module_raw["holding"][event.address + offset] = value

    def fail_module_requests(self, error: Exception | None) -> None:
        """Unit 255 fails every request: a gateway that is no 879-9000."""
        self._module_failure = error
        for connection in self.connections:
            connection.for_unit(MODULE_UNIT_ID).fail_requests(error)

    def fail_module_read(self, address: int, error: Exception) -> None:
        """Unit 255 refuses the holding block starting at ``address``."""
        self._module_read_failures.append((address, error))
        for connection in self.connections:
            connection.for_unit(MODULE_UNIT_ID).fail_read(
                address, error, register_type="holding"
            )

    def fail_read_band(self, address: int) -> None:
        """The meter refuses the holding block starting at ``address``."""
        self._read_failures.append((address, IllegalDataAddressError()))
        for connection in self.connections:
            connection.for_unit(1).fail_read(
                address, IllegalDataAddressError(), register_type="holding"
            )

    def fail_requests(self, error: Exception | None) -> None:
        self._request_failure = error
        for connection in self.connections:
            connection.for_unit(1).fail_requests(error)


@pytest.fixture
def mock_modbus(monkeypatch):
    """The connection the core modbus integration hands out, in memory.

    `params_seen` records every connection the integration asked for - one
    per (re)load, since the last unit released closes the shared one.
    """
    shared = SharedMockModbus()
    monkeypatch.setattr(CORE_CONNECTION, shared)
    return shared
