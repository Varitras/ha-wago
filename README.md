# WAGO 879 Energy Meter

A Home Assistant custom integration for the WAGO 879-3000 energy meter
fitted with the **879-9000** Modbus TCP/RTU module (see
[Supported devices](#supported-devices)).
It reads the meter over Modbus TCP through Home Assistant's core `modbus`
integration and **never writes** to it - there is no register on this meter
that this integration sets.

## What it reads

Four groups of registers. The two measured groups each have their own poll
interval; the identity and module groups are read once, when the entry is set
up.

- **Measurements** - per-phase and total voltage, current, frequency, active,
  reactive and apparent power, power factor; with them the status words:
  current quadrant, phase quadrants and power-down counter.
- **Energy** - total, per-phase and per-tariff (T1-T4) active and reactive
  energy counters, the reactive-only per-quadrant (Q1-Q4) split, and the
  running day counters (total and per phase).
- **Identity** - serial number, meter code, protocol, firmware and hardware
  version, Modbus unit id, CT ratio (when the meter reports one), rated
  current, data type and combination code.
- **Module** - the 879-9000's own settings, read at setup from its Modbus
  unit 255: serial number, firmware and bootloader version, DHCP and NTP on
  or off, address, netmask, gateway, DNS and NTP servers, host name, serial
  port, baud rate, parity and timeout. The module is a device of its own, the meter is linked
  to it, and every value is a diagnostic entity. Behind another gateway
  nothing of this appears.

### Entity visibility

| Group | Default state | Notes |
|---|---|---|
| Measurements (voltage, current, frequency, power, power factor) | enabled | regular sensors |
| Energy: import and export counters and their per-phase splits | enabled | `total_increasing`, kept in kWh/kvarh, so statistics adopted from a YAML setup (see below) continue |
| Energy: totals and their per-phase splits | enabled | `total`: what they count is set by the meter's combination code - import minus export on the tested meter, so a feed-in surplus makes them fall or go negative; other codes count the sum or one direction only. The code is in the diagnostics download (`combination_code`). Same kWh/kvarh units |
| Energy: per-tariff (T1-T4) and reactive per-quadrant (Q1-Q4) split counters, day counters (total and per phase) | **disabled by default** | a direct-connected meter without tariff switching holds zero in most of these; enable per entity if needed |
| Energy: `tariff` (the active tariff word) | enabled, **diagnostic** | |
| Identity: rated current | **disabled by default**, diagnostic | rarely useful day to day |
| Identity: CT ratio, Modbus unit id | enabled, **diagnostic** | |
| Status: power-down counter, phase quadrants | **disabled by default**, diagnostic | polled with the measurements |
| Status: current quadrant | enabled, **diagnostic** | polled with the measurements |

Voltage average, current average and the CT ratio sit on registers the WAGO
manual shades grey; a direct-measuring meter leaves them at zero. They are
created only when the meter reports a non-zero voltage average or CT ratio at
setup - current average follows voltage average, since 0 A is a real reading
at no load. On a meter that leaves them empty they do not appear, and sensors
created by an earlier version show as no longer provided and can be deleted.

The serial number, meter code, protocol version, firmware and hardware
versions, data type and combination code are not entities at any enablement
level. Serial number, firmware and hardware version appear on the device card;
the others are in the diagnostics download.

## Supported devices

- **Tested:** the WAGO 879-3000 in its 4PU variant (direct measuring, meter
  code 1111) behind an 879-9000 module, over Modbus TCP.
- **Expected to work, untested:** the other meters WAGO lists for the
  879-9000 module - 879-3001 (4PU, MID), 879-3020 and 879-3021 (4PS, the
  latter MID) and 879-3040 (2PU CT). WAGO documents one register map for the
  4PU, 4PS and 2PU CT variants; a variant that fills registers the 4PU leaves
  empty gets the matching sensors (voltage and current average, CT ratio),
  see [Entity visibility](#entity-visibility). Setup refuses a device whose
  meter code is none of these three variants, and a meter set to a data type
  other than the standard one (float).
- **Not supported:** other WAGO meters, other Modbus RTU devices behind the
  module's RS232 port, and the 879-9000 over Modbus RTU.

## Use cases

- **Energy dashboard** - use *Active energy import* as grid consumption and
  *Active energy export* as return to grid. *Active energy total* follows
  the meter's combination code and can fall, so it is not the right source
  for the dashboard.
- **Phase balance** - compare current and active power per phase to spot a
  phase that carries most of the load.
- **Supply quality** - watch the phase and line voltages and the frequency,
  and be told when they leave the tolerated band.

## Examples

Be notified when a phase voltage stays below the lower limit of EN 50160
(230 V - 10 %) for a minute:

```yaml
automation:
  - alias: "Low voltage on L1"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.wago_3456_voltage_l1
        below: 207
        for: "00:01:00"
    actions:
      - action: persistent_notification.create
        data:
          message: "Voltage L1 is {{ states('sensor.wago_3456_voltage_l1') }} V"
```

A direct-measuring meter does not report a voltage average. The **Min/Max**
helper (Settings -> Devices & services -> Helpers) builds one from the three
phase voltages, set to *arithmetic mean*.

## Requirements

- Home Assistant **2026.9** or newer (the minimum this integration is tested
  against; see `hacs.json`).
- A WAGO 879-3000 meter fitted with the **879-9000** Modbus module, reachable
  over TCP.

## Installation (HACS)

1. In HACS, add this repository as a custom repository (category:
   Integration) if it is not already listed.
2. Install "WAGO 879 Energy Meter" and restart Home Assistant.
3. Add the integration from **Settings -> Devices & services -> Add
   integration** and fill in:

   | Field | What to enter |
   |---|---|
   | Host | IP address or host name of the 879-9000 module; modules found in Home Assistant's subnets are listed |
   | Port | TCP port of the module; 502 unless it was changed there |
   | Modbus unit id | the address set on the meter itself (factory setting 1) |
   | Poll interval for measurements | seconds between reads of voltage, current, power; default 15 |
   | Poll interval for energy counters | seconds between reads of the counters; default 300 |

   The integration reads the meter's serial number before it saves anything,
   so a wrong address or unit id is reported right away. Host, port and unit
   id can be changed later with **Reconfigure**, the intervals under
   **Configure**.

To update, install the new version in HACS and restart Home Assistant;
existing entries are migrated on the next start.

## Installation (manual)

Copy `custom_components/wago_879` from this repository into the
`custom_components` folder of the Home Assistant configuration directory,
restart Home Assistant and add the integration as in step 3 above. To
update, replace the folder and restart.

## Discovery

The integration searches for 879-9000 modules the way WAGO's
configuration tool does: a UDP broadcast to port 20000, sent to the
broadcast addresses of the network adapters enabled under **Settings ->
System -> Network** (with only the default adapter, that is
255.255.255.255).

- **When adding the integration**, the host field lists the modules found;
  an address can still be typed.
- **In the background**, from the start of Home Assistant - once the
  integration is loaded, which takes an enabled entry - every 15 minutes
  until Home Assistant stops:
  - a module with a meter that is not set up yet appears under **Discovered**
    (only a meter on port 502 and unit id 1; any other is added by hand).
    A meter that answered is not asked again during the same run of Home
    Assistant; one that did not answer, or was refused for its data type,
    is asked again by the next search;
  - a module that turned up at a new address takes its entry along, once it
    answers there with its own serial number - the entry's host is updated
    and the entry reloaded. An entry set up with a host name keeps it.

## Module settings

**Configure -> Module settings** changes the 879-9000's network and Modbus
settings the way WAGO's configuration tool does: DHCP, address, netmask,
gateway, DNS and NTP servers, NTP on or off, host name and the Modbus
timeout. The page reads the module when it opens, and saving writes only
when something changed, or every field again after a save the module did
not accept - both setting blocks, then "store" and "apply".
An empty server field means "not set".

- The strict checks apply to what was changed: a value the module already
  holds, set by another tool, does not block saving something else.
- The serial side (RS232, 115200 baud, even parity) is fixed to the meter;
  it is shown on the module's device page, not offered here.
- A new fixed address, or switching DHCP off, takes the entry along, unless
  the entry was set up with a host name, which it keeps; with DHCP the search
  finds the module again, as long as it answers the search.
- When the module stores the settings but does not confirm using them, the
  page says so; it uses them after its next restart at the latest.
- Two pages saved at once are written one after the other.
- The page appears once a setup has reached the module. A module that
  misses a request at setup keeps its page and device. One that answers as
  another device, or refuses its version block with the exception "illegal
  function", "illegal data address" or one of the two gateway exceptions, is
  removed with its entities.
  A module device the entry no longer reaches can also be deleted from its
  device page.

## Migrating from a YAML `modbus:` block

If the meter was previously set up through a YAML `modbus:` block (the usual
way before this integration existed):

1. **Back up** your configuration.
2. **Remove** the meter's `modbus:` block from `configuration.yaml` (or the
   file it was split into).
3. **Restart** Home Assistant.
4. **Add the integration** through the UI as above, using the same host.

On its first setup the integration looks for thirteen sensors of the
`modbus` platform by their `unique_id`, adopts their existing entity ids, and
removes the old YAML-backed registry entries - the corresponding entities keep
their entity id and their recorded history/statistics rather than starting
over under a new id. Setup is refused, unadopted, if any of those legacy
entities are still live (i.e. the YAML block was not actually removed).

Only these `unique_id` values are recognised; a sensor with any other, or
without one, is not adopted, and its history stays under its old entity id:

| `unique_id` | Becomes |
|---|---|
| `WagoSpannungL1`, `WagoSpannungL2`, `WagoSpannungL3` | voltage L1-L3 |
| `WagoStromL1`, `WagoStromL2`, `WagoStromL3` | current L1-L3 |
| `WagoWirkleistungGesamt` | active power total |
| `WagoWirkleistungL1`, `WagoWirkleistungL2`, `WagoWirkleistungL3` | active power L1-L3 |
| `WagoWirkenergieTotal` | active energy total |
| `WagoWirkenergieBezug` | active energy import |
| `WagoWirkenergieLieferung` | active energy export |

After step 3 Home Assistant shows those entities as "unavailable" (restored)
until the integration adopts them; that is expected and does not block the
adoption. Only an entity a platform is really serving does.

## Entity naming

The device is called `WAGO <last four digits of the serial>`, and every
entity is named after it: `sensor.wago_3456_voltage_l1`, shown as
"WAGO 3456 Voltage L1". The model is not part of the name - it belongs on the
device card, and naming entities after one model would age badly once this
integration serves further WAGO meters. The config entry carries the same
name, so nothing shown in the integrations list, in an entity id or in a
friendly name depends on an address that changes when the meter moves. An
entry from an earlier version that was titled with the address is renamed
once on the next start; a title you chose yourself is kept.

Entities adopted from a YAML `modbus:` block keep their old entity ids, as
described above.

Earlier versions had no device name and so built entity ids from the entry
title, i.e. from the meter's address (`sensor.192_0_2_10_voltage_l1`). Those
ids are renamed once, on the next setup, and their recorded history and
statistics move with them. Only ids in exactly that generated form are
touched: an adopted id and an id renamed by hand are left as they are, and an
id whose new name is already taken keeps its old one, with a warning in the
log.

## Poll intervals

The two measured groups have independent, configurable intervals, matching
the YAML setup the adoption was written for; the identity and module groups
are read once at setup and have no interval:

- **Measurement interval** - the instantaneous values (voltage, current,
  power, ...) and the status words (quadrants and power-down counter);
  default 15 seconds.
- **Energy interval** - the energy counters; default 300 seconds.

Both can be changed under **Configure** (**Configure -> Poll intervals** when
the module settings page is offered too), within 5-3600 seconds.

A poll that fails keeps the last values; only the fourth failed poll in a row
marks the entities unavailable, and the next good poll brings them back. A
meter whose link is down is logged at *info*, not as an error.

## Known limitations

- **The meter is read-only.** Switching the tariff, resetting the day
  counters or changing the meter's Modbus settings is not possible from Home
  Assistant; only the 879-9000 module's own settings can be written.
- **Module settings were checked against one module**, firmware 1.0.856.
  How long the module takes to use a new address is not known; a write it
  does not confirm is reported, and the search follows a module that moved.
- **Only the 4PU variant is tested** (see [Supported devices](#supported-devices)).
- **CT ratio** is shown as the two raw words the meter sends. The manual
  prints its example in a way that leaves open whether they are decimal or
  hexadecimal, and no CT meter was available to settle it.
- **Registers the manual shades grey** get a sensor only when the meter
  reports a non-zero value at setup; a meter that starts filling them later
  needs the integration reloaded.
- **One meter per entry, one meter per module**: the 879-9000's RS232 port
  connects exactly one meter, so several meters mean several modules and
  several entries.
- **At most four Modbus TCP connections** per 879-9000 module, according to
  WAGO's data sheet. Home Assistant uses one per module; every other program
  polling the same module takes one of the remaining three.
- **Discovery stays within Home Assistant's subnets.** Routers do not pass
  the search broadcast on; a module in another subnet is added by address.
  A module leaves some searches unanswered, so each search asks three times.

## Troubleshooting

- **"The meter did not answer"** when adding it - check the host and port
  (Modbus TCP uses 502) and that the 879-9000 module is reachable from Home
  Assistant; the Modbus unit id has to match the one set on the meter.
- **"Another integration already uses this address with different link
  settings"** - another Modbus configuration talks to the same address and
  port with other settings, Modbus over TLS for one. Remove the duplicate.
- **Setup keeps retrying after a migration** - Home Assistant shows a repair
  issue under **Settings -> System -> Repairs** saying what is in the way,
  usually a `modbus:` block that is still loaded.
- **"answers as serial ..., but this entry belongs to serial ..."** - a
  different meter answers at the saved address. Use **Reconfigure** to point
  the entry at the right address, or add the other meter as its own entry.
- **A module is not listed** when adding the integration, or never
  appears under Discovered - the search only reaches the subnets of the
  adapters enabled under **Settings -> System -> Network**, and routers do
  not pass it on. Home Assistant in a container needs host networking, and
  a firewall on its host has to let in UDP replies from port 20000. Adding
  the module by its address works regardless.
- **More detail** - enable debug logging for the integration:

  ```yaml
  logger:
    logs:
      custom_components.wago_879: debug
  ```

  The integration's **Download diagnostics** gives the readings and settings
  with the address and serial number removed, ready to attach to an issue.

## Removal

1. **Settings -> Devices & services -> WAGO 879 Energy Meter**, open the
   entry's menu and choose **Delete**. This removes the meter and module
   devices and their entities; the history recorded under their entity ids stays in the
   database until the recorder purges it.
2. Remove it in HACS, or delete `custom_components/wago_879` if it was
   copied by hand, and restart Home Assistant.

## Setting up a development environment

```sh
python -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python .github/scripts/install_core_modbus_requirements.py
```

The second command brings Home Assistant, the test plugin and the gate tools
except `gitleaks`, a separate binary (`check.sh` needs 8.30 or newer);
the third adds what core's `modbus` integration needs (`pymodbus` and friends).
That step is separate because those versions are not this repository's to
choose: `manifest.json` declares `modbus-connection[tmodbus]>=4.10.0` with a
deliberately open bound, and the exact pins are read from the manifest of the
Home Assistant release that just got installed. Without it, importing the
integration fails with `ModuleNotFoundError: No module named 'pymodbus'` before
the first test runs.

`check.sh` runs the same step first, so an environment built this way and one
that has drifted end up equal either way.

## Running the gates

Every gate that can run locally runs through one script:

```sh
PYTHON=/path/to/venv/bin/python .github/scripts/check.sh
```

It is a POSIX shell script, so on Windows it is run through WSL rather than
from PowerShell.

It runs, in order: `ruff check`, `ruff format --check`, `mypy`, `pip-audit`,
`gitleaks` (over the full history, using `.gitleaks.toml`), the test suite
with coverage, and a mutation-testing pass that verifies the tests actually
fail when the code they guard is broken. An optional second Home Assistant
version can be checked too:

```sh
MIN_HA_PYTHON=/path/to/min-ha-venv/bin/python .github/scripts/check.sh
```

Without `MIN_HA_PYTHON` that run is skipped, and the script's final line says
so - a skipped gate that announces itself is honest, one that passes silently
is not.

The oldest supported release needs the older test plugin, in an environment
of its own (the two plugins must never be installed together):

```sh
python -m venv min-ha-venv
min-ha-venv/bin/pip install "pytest-homeassistant-custom-component==0.13.363" pytest-timeout -r requirements.txt
```

Three more checks run **only on GitHub**, because they need its runners or
actions: HACS validation (`validate.yml`), hassfest (`hassfest.yaml`) and
CodeQL (`codeql.yml`). A green `check.sh` therefore says nothing about them.

CI (see `.github/workflows/`) runs the gates of `check.sh` as separate jobs -
the tests against both Home Assistant versions, `mypy` and the mutation pass
against the current one, `gitleaks` over the full history - plus those three - on every push
to a branch other than Dependabot's and on every pull request; HACS
validation and hassfest also run nightly, CodeQL weekly.

The test suite fails whenever Home Assistant logs that the integration uses
something deprecated. A separate workflow, `ha-next.yml`, also runs only on
GitHub: every Monday, and by hand, it runs the suite against the newest Home
Assistant on PyPI, betas included. A red run there is an early warning about
the next release, not a blocker for merging.

A fresh clone of this repository has **no pre-push hook** - the hook is a
local, untracked convenience, not part of the repository. CI is the portable
twin every clone gets regardless of local setup.
