"""Every sequenced Calamares `module@instance` must be declared.

Regression test: `shellprocess@recovery` was added to the exec sequence
without an `instances:` entry, so Calamares fell back to its bundled
example shellprocess config (`/usr/local/bin/slowloris`) and the install
failed mid-exec in the recovery-candidate VM proof.
"""

import subprocess
from pathlib import Path

import pytest
import yaml

CALAMARES = Path(__file__).resolve().parents[1] / "image" / "calamares"


def _settings() -> dict:
    return yaml.safe_load((CALAMARES / "settings.conf").read_text())


def test_sequenced_instances_are_declared_with_existing_configs() -> None:
    settings = _settings()
    instances = {
        (entry["module"], entry["id"]): entry["config"]
        for entry in settings.get("instances", [])
    }
    sequenced = [
        step
        for phase in settings["sequence"]
        for step in next(iter(phase.values()))
    ]
    instanced = [step for step in sequenced if "@" in step]
    assert instanced, "expected instanced modules in the sequence"
    for step in instanced:
        module, instance = step.split("@", 1)
        assert (module, instance) in instances, f"{step} not declared in instances:"
        config = CALAMARES / "modules" / instances[(module, instance)]
        assert config.is_file(), f"{step} config {config.name} missing"


def test_recovery_instance_points_at_recovery_config() -> None:
    settings = _settings()
    instances = {
        (entry["module"], entry["id"]): entry["config"]
        for entry in settings.get("instances", [])
    }
    assert instances[("shellprocess", "recovery")] == "shellprocess-recovery.conf"


def _check_shellprocess_script(path: Path) -> None:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    timeout = config.get("timeout")
    assert type(timeout) is int and 0 < timeout <= 3600, (
        f"{path.name}: timeout must be an integer from 1 to 3600 seconds"
    )
    script = config.get("script")
    assert isinstance(script, list) and script, f"{path.name}: script must be a non-empty list"
    for index, command in enumerate(script, start=1):
        entry = f"{path.name}: script entry {index}"
        assert isinstance(command, str) and command.strip(), f"{entry} must be a non-empty string"
        if command.startswith("-"):
            assert path.stem.endswith("-cleanup"), f"{entry} may ignore failures only during cleanup"
            command = command[1:]
            assert command.strip(), f"{entry} must name a command after the ignore-exit prefix"
        result = subprocess.run(["bash", "-n"], input=command, text=True, capture_output=True)
        assert result.returncode == 0, f"{entry} has invalid shell syntax: {result.stderr.strip()}"


def test_shellprocess_configs_have_bounded_timeouts_and_valid_commands() -> None:
    configs = sorted((CALAMARES / "modules").glob("shellprocess-*.conf"))
    assert configs, "no shellprocess module configurations were found"
    for config in configs:
        _check_shellprocess_script(config)


@pytest.mark.parametrize(
    ("config", "error"),
    [
        ({"timeout": 0, "script": ["true"]}, "timeout must be an integer from 1 to 3600 seconds"),
        ({"timeout": "60", "script": ["true"]}, "timeout must be an integer from 1 to 3600 seconds"),
        ({"timeout": True, "script": ["true"]}, "timeout must be an integer from 1 to 3600 seconds"),
        ({"timeout": 60, "script": []}, "script must be a non-empty list"),
        ({"timeout": 60, "script": ["  "]}, "script entry 1 must be a non-empty string"),
        ({"timeout": 60, "script": ["if true;"]}, "script entry 1 has invalid shell syntax"),
        ({"timeout": 60, "script": ["-true"]}, "script entry 1 may ignore failures only during cleanup"),
    ],
)
def test_bad_shellprocess_config_names_the_invalid_field(tmp_path, config, error) -> None:
    path = tmp_path / "shellprocess-fixture.conf"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    with pytest.raises(AssertionError, match=rf"shellprocess-fixture\.conf: {error}"):
        _check_shellprocess_script(path)
