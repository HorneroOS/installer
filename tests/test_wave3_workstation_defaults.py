"""Workstation defaults for services, Btrfs mount options, and Studio realtime."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "image" / "calamares" / "modules"


def test_services_systemd_enables_oomd_paccache_and_fstrim() -> None:
    conf = yaml.safe_load((MODULES / "services-systemd.conf").read_text(encoding="utf-8"))
    by_name = {unit["name"]: unit for unit in conf["units"]}
    for unit_name in ("systemd-oomd.service", "paccache.timer", "fstrim.timer"):
        assert by_name.get(unit_name) == {
            "name": unit_name,
            "action": "enable",
            "mandatory": False,
        }


def test_btrfs_mount_options_include_noatime_and_zstd() -> None:
    mount = yaml.safe_load((MODULES / "mount.conf").read_text(encoding="utf-8"))
    btrfs = next(
        entry for entry in mount["mountOptions"] if entry.get("filesystem") == "btrfs"
    )
    assert "noatime" in btrfs["options"]
    assert "compress=zstd:1" in btrfs["options"]
