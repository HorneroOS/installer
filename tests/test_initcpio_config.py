"""Initramfs generation contracts learned from a real failed install.

On the maintainer's ASUS (UEFI, Btrfs, LUKS root, encrypted swap),
Calamares generated an mkinitcpio.conf with a duplicate `encrypt` hook
and an `openswap` hook that exists neither in stock mkinitcpio nor in
the target, so `mkinitcpio` exited 1 after partitioning. These tests
pin the configuration side of that failure.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MODULES = ROOT / "image/calamares/modules"


def test_initcpiocfg_keeps_single_encrypt_hook_source():
    conf = yaml.safe_load((MODULES / "initcpiocfg.conf").read_text(encoding="utf-8"))
    append = conf["hooks"]["append"]
    # Exactly one configured `sd-encrypt` (the bootloader-layout contract);
    # the duplicate seen on hardware came from generation, not config.
    assert append.count("sd-encrypt") == 1
    assert append == ["sd-encrypt", "filesystems", "fsck"]


def test_swap_choices_never_generate_openswap():
    # `file` is safe (Btrfs swapfile on /@swap via fstab, no openswap
    # hook). Swap partition (`small`) and hibernation (`suspend`) are
    # never offered because LUKS2 is pre-checked and stock mkinitcpio
    # does not ship `openswap`. Default remains `none` (zram is enabled).
    conf = yaml.safe_load((MODULES / "partition.conf").read_text(encoding="utf-8"))
    assert conf["userSwapChoices"] == ["none", "file"]
    assert "small" not in conf["userSwapChoices"]
    assert "suspend" not in conf["userSwapChoices"]
    assert "partition" not in conf["userSwapChoices"]
    assert conf["initialSwapChoice"] == "none"
