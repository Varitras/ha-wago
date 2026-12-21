"""The CI workflow must test the Home Assistant release it claims to test.

The "current" job takes Home Assistant's own test plugin, pytest-homeassistant,
whose version is the Home Assistant release it pins. A floor such as
`pytest-homeassistant>=2026.11` lets pip settle on an older release without a
word when the newest one does not fit, and an unpinned name can land on a beta
or on an unrelated package of that name from 2020. So the job pins the newest
final release exactly. The old plugin, pytest-homeassistant-custom-component,
ended with Home Assistant 2026.10; a job resolving through it stays green on an
ever older release.

The "minimum" job is the other end: it pins the old plugin's release that
ships exactly the Home Assistant version hacs.json declares, so an API that
does not exist yet on that release is caught before a user meets it.

Only the selection logic is exercised - no PyPI access, so this stays a fast
unit test rather than a network-dependent one.
"""

import importlib.util
import json
from pathlib import Path
import re

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".github" / "scripts" / "resolve_test_plugin.py"
WORKFLOW = REPO / ".github" / "workflows" / "test.yaml"
CHECK = REPO / ".github" / "scripts" / "check.sh"
TEST_REQUIREMENTS = REPO / "requirements_test.txt"
# The gates that must judge a change the same way on a laptop and in CI.
GATE_TOOLS = ("ruff", "mypy", "pip-audit")


def _load():
    spec = importlib.util.spec_from_file_location("resolve_test_plugin", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


resolve_test_plugin = _load()


def _release(yanked: bool = False) -> list[dict]:
    return [{"yanked": yanked}]


def test_the_newest_final_release_wins_over_newer_betas():
    releases = {
        "2026.12.0b3": _release(),
        "2026.11.3": _release(),
        "2026.11.2": _release(),
    }

    assert resolve_test_plugin.newest_final(releases) == "2026.11.3"


def test_versions_are_compared_numerically_not_as_text():
    """ "2026.9.4" must not outrank "2026.11.0" - which it does as a string."""
    releases = {"2026.9.4": _release(), "2026.11.0": _release()}

    assert resolve_test_plugin.newest_final(releases) == "2026.11.0"


def test_the_unrelated_package_of_2020_is_never_taken():
    """Releases 0.1.x of that name are another project, not a Home Assistant."""
    releases = {"0.1.3": _release(), "2026.11.3": _release()}

    assert resolve_test_plugin.newest_final(releases) == "2026.11.3"


def test_a_yanked_or_empty_release_is_skipped():
    releases = {
        "2026.11.4": _release(yanked=True),
        "2026.11.5": [],
        "2026.11.3": _release(),
    }

    assert resolve_test_plugin.newest_final(releases) == "2026.11.3"


def test_nothing_usable_fails_loudly():
    """Falling back to "install whatever" would put a beta or an old release back."""
    with pytest.raises(SystemExit):
        resolve_test_plugin.newest_final(
            {"2026.12.0b3": _release(), "0.1.3": _release()}
        )


def test_the_newest_final_release_is_pinned_exactly(monkeypatch, capsys):
    monkeypatch.setattr(
        resolve_test_plugin,
        "_fetch",
        lambda _url: {"releases": {"2026.11.3": _release(), "2026.12.0b3": _release()}},
    )

    resolve_test_plugin.main(["resolve_test_plugin.py", "latest-stable-ha"])

    assert capsys.readouterr().out.strip() == (
        "TEST_PLUGIN_SPEC=pytest-homeassistant[bluetooth]==2026.11.3"
    )


def test_an_explicit_requirement_is_passed_through(capsys):
    """A pinned entry must reach pip unchanged - and must not trigger a PyPI
    lookup."""
    resolve_test_plugin.main(
        ["resolve_test_plugin.py", "pytest-homeassistant-custom-component==0.13.363"]
    )

    assert capsys.readouterr().out.strip() == (
        "TEST_PLUGIN_SPEC=pytest-homeassistant-custom-component==0.13.363"
    )


def _steps_of(job: str) -> list:
    """The lines of one workflow job that DO something - not the comments
    that talk about it. A comment explaining why a file is NOT used satisfies
    a plain substring search for that file."""
    workflow = WORKFLOW.read_text(encoding="utf-8")
    start = workflow.index(f"  {job}:")
    rest = workflow[start + 1 :]
    end = re.search(r"^  \w+:\s*$", rest, flags=re.MULTILINE)
    body = workflow[start : start + 1 + end.start()] if end else workflow[start:]
    return [line for line in body.splitlines() if not line.strip().startswith("#")]


def _minimum_job_label() -> str:
    labels = re.findall(
        r'- name: "(minimum[^"]*)"', WORKFLOW.read_text(encoding="utf-8")
    )
    assert len(labels) == 1, f"expected one minimum job, found {labels}"
    return labels[0]


def test_the_minimum_job_names_the_version_hacs_declares():
    """Three places say which Home Assistant is the oldest supported one -
    hacs.json, the pinned plugin release, and the job's own name. The pin can
    only be checked with PyPI (check_min_ha.py does that inside the job); the
    label can be checked here, and it is the half that lies to a reader."""
    declared = json.loads((REPO / "hacs.json").read_text(encoding="utf-8"))[
        "homeassistant"
    ]
    release = ".".join(declared.split(".")[:2])

    assert release in _minimum_job_label(), (
        f"hacs.json declares {declared} as the minimum, but the matrix job is "
        f'called "{_minimum_job_label()}". Raise the job name AND its pinned '
        "plugin release together - the pin is what decides what is tested."
    )


def test_the_minimum_job_actually_checks_the_version_it_installed():
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert "check_min_ha.py" in workflow, (
        "the minimum job does not verify the Home Assistant it installed, so "
        "a wrong pin runs green under the right label"
    )
    assert re.search(r"if:\s*matrix\.check-declared-minimum", workflow)
    assert "check-declared-minimum: true" in workflow, (
        "no matrix entry opts into the check, so it never runs"
    )


def test_a_patch_release_still_counts_as_the_declared_minimum():
    """hacs.json names a patch; the plugin pins whichever patch of that
    feature release it ships. Comparing them literally would fail the job for
    being right."""
    namespace: dict = {}
    source = (REPO / ".github" / "scripts" / "check_min_ha.py").read_text(
        encoding="utf-8"
    )
    body = source[source.index("def feature_release") : source.index("def main")]
    exec(compile(body, "check_min_ha.py", "exec"), namespace)  # noqa: S102
    feature_release = namespace["feature_release"]

    assert feature_release("2026.9.4") == feature_release("2026.9.0")
    assert feature_release("2026.10.0") != feature_release("2026.9.0")


def test_the_test_job_resolves_a_final_home_assistant():
    steps = _steps_of("pytest")

    assert any("resolve_test_plugin.py" in line for line in steps), (
        "the test job installs the plugin some other way than through the "
        "resolver, so it can land on a Home Assistant beta"
    )
    assert any('plugin: "latest-stable-ha"' in line for line in steps), (
        "no matrix entry asks the resolver for the newest final release"
    )
    assert not [line for line in steps if "requirements_test.txt" in line], (
        "the unpinned requirements file is back in the test job"
    )


def test_the_test_job_runs_the_whole_suite_and_the_mutations():
    steps = _steps_of("pytest")

    assert any('pytest tests/ -q -m ""' in line for line in steps), (
        'the e2e tests are deselected by default; CI has to pass -m ""'
    )
    assert any("mutate.py .github/mutations" in line for line in steps), (
        "a green suite says the tests pass, not that they would catch anything"
    )


def test_the_type_check_runs_the_same_home_assistant_as_the_test_job():
    """A checker that vouches for another release vouches for nothing."""
    steps = _steps_of("mypy")

    assert any("resolve_test_plugin.py latest-stable-ha" in line for line in steps), (
        "the type check resolves its Home Assistant some other way than the "
        "job whose type surface it is supposed to be checking"
    )
    # Reading one pinned line out of requirements_test.txt is fine; installing
    # the whole file is not - it carries the unpinned plugin.
    assert not [line for line in steps if "-r requirements_test.txt" in line], (
        "the unpinned requirements file is installed wholesale, so this job "
        "can pull a Home Assistant beta the tests never run against"
    )


@pytest.mark.parametrize("job", ["pytest", "mypy"])
def test_every_job_that_imports_the_integration_equips_it(job):
    """Importing this integration imports core's modbus, which imports pymodbus
    at module level. Nothing the jobs install brings pymodbus in, so a job
    without this step dies during collection - and a job that keeps it while
    its sibling loses it makes the two ends of the matrix disagree about which
    Modbus library is under test. test_guards.py holds the other half: the same
    step in .github/scripts/check.sh."""
    steps = _steps_of(job)

    assert any("install_core_modbus_requirements.py" in line for line in steps), (
        f'the "{job}" job imports the integration without installing the Modbus '
        "requirements of the Home Assistant it just installed"
    )


def test_the_workflow_still_runs_ruff_pinned():
    """Formatting that only one machine checks survives until the first
    commit written somewhere else; an unpinned Ruff enforces whatever it
    decided this week. The pin itself lives in requirements_test.txt."""
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert "run: ruff check ." in workflow
    assert "run: ruff format --check ." in workflow
    assert _reads_pin_from_requirements(workflow, "ruff")


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def test_the_secret_scan_in_ci_is_the_local_one():
    """Same command, same rules, whole history: the action CI used before
    scanned nothing on the push of a --no-ff merge."""
    check = CHECK.read_text(encoding="utf-8")
    command = re.search(r"^gitleaks git .*$", check, flags=re.MULTILINE).group()
    steps = _steps_of("gitleaks")

    assert any(line.strip() == f"run: {command}" for line in steps)
    assert any("fetch-depth: 0" in line for line in steps)


def test_ci_scans_with_a_gitleaks_check_sh_accepts():
    """Two gitleaks versions judged the same commits differently."""
    floor = re.search(
        r"^GITLEAKS_MIN=(\S+)$", CHECK.read_text(encoding="utf-8"), re.MULTILINE
    )
    pinned = re.search(r'GITLEAKS_VERSION: "([^"]+)"', "\n".join(_steps_of("gitleaks")))

    assert _version(pinned.group(1)) >= _version(floor.group(1))


def _pins_of(text: str) -> dict[str, str]:
    """Every `tool==version` in a text, whatever quotes it sits in."""
    return {
        tool: version
        for tool, version in re.findall(r"([a-z-]+)==([\d.]+)", text)
        if tool in GATE_TOOLS
    }


def _reads_pin_from_requirements(workflow: str, tool: str) -> bool:
    """Whether the workflow installs `tool` at the version requirements_test.txt names."""
    return f"grep -E '^{tool}==' requirements_test.txt" in workflow


def test_every_gate_has_one_pin_and_the_workflow_reads_it():
    """One pin per tool, in requirements_test.txt, and CI takes it from there.

    The workflow used to carry its own copy of each version. Dependabot reads
    requirements files and not run: steps, so its first bump raised one copy
    and left the other - a formatter in CI that reflows differently from the
    one deciding locally, a red build nobody changed. A literal version for a
    gate tool in the workflow is that second copy coming back.
    """
    workflow = WORKFLOW.read_text(encoding="utf-8")
    locally = _pins_of(TEST_REQUIREMENTS.read_text(encoding="utf-8"))

    assert set(locally) == set(GATE_TOOLS), (
        f"requirements_test.txt must pin every gate tool with ==: {locally}"
    )
    literal_in_ci = _pins_of(workflow)
    assert not literal_in_ci, (
        f"the workflow pins {literal_in_ci} itself - read the version from "
        "requirements_test.txt instead, so Dependabot moves the only copy"
    )
    not_read = [
        tool for tool in GATE_TOOLS if not _reads_pin_from_requirements(workflow, tool)
    ]
    assert not not_read, (
        f"the workflow does not take {not_read} from requirements_test.txt - "
        "an unpinned install enforces whatever the tool released this week"
    )


def test_the_pin_reader_matches_the_workflow_line_exactly():
    """Proof-of-red for the helper above: the shape it looks for, and a
    near miss that must not count."""
    exact = "run: pip install \"$(grep -E '^ruff==' requirements_test.txt)\""
    near_miss = 'run: pip install "$(grep ruff requirements_test.txt)"'
    assert _reads_pin_from_requirements(exact, "ruff")
    assert not _reads_pin_from_requirements(near_miss, "ruff")


def test_the_step_reader_skips_comments_and_stops_at_the_next_job():
    """Proof-of-red for the helper the checks above rely on."""
    steps = _steps_of("mypy")

    assert steps and steps[0].strip() == "mypy:"
    assert not any(line.strip().startswith("#") for line in steps)
    assert not any(line.strip() == "pytest:" for line in steps), (
        "the reader ran into the next job"
    )


def test_the_local_test_environment_uses_the_plugin_the_current_job_uses():
    """check.sh runs the current job's suite locally; on the old plugin it
    would test Home Assistant 2026.10 forever. The two plugins pin different
    Home Assistants and must never be installed together."""
    names = [
        re.split(r"[<>=!~\[ ;]", line.strip(), maxsplit=1)[0].lower()
        for line in TEST_REQUIREMENTS.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith(("#", "-r"))
    ]

    assert "pytest-homeassistant" in names
    assert "pytest-homeassistant-custom-component" not in names
