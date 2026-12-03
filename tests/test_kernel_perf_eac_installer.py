"""M3 installer tests: M2 kernel providers, CachyOS Level 1, 7 perf profiles, EAC UEFI entry, and opt-in launchers."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CALAMARES = ROOT / "image/calamares"
M2_HORNERO = ROOT.parent.parent / "hornero-perf" / "hornero"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


inst_plan_mod = _load("installation_plan_m3", ROOT / "scripts/installation_plan.py")
renderer_mod = _load("render_installer_catalogue_m3", ROOT / "scripts/render-installer-catalogue.py")
plan_mod = _load("apply_system_plan_m3", CALAMARES / "apply-system-plan.py")
choices_mod = _load("apply_system_choices_m3", CALAMARES / "apply-system-choices.py")
verify_mod = _load("verify_install_m3", CALAMARES / "verify-install.py")
defaults_mod = _load("configure_user_defaults_m3", CALAMARES / "configure-user-defaults.py")
ALLOWLIST = plan_mod.load_allowlist()


def _base_target(tmp_path: Path) -> Path:
    root = tmp_path / "target"
    (root / "etc/pacman.d").mkdir(parents=True)
    (root / "etc/default").mkdir(parents=True)
    (root / "etc/systemd/system/multi-user.target.wants").mkdir(parents=True)
    (root / "usr/lib/systemd/system").mkdir(parents=True)
    (root / "usr/lib/hornero").mkdir(parents=True)
    (root / "usr/lib/systemd/boot/efi").mkdir(parents=True)
    (root / "boot/grub").mkdir(parents=True)
    (root / "etc/pacman.conf").write_text(
        "[options]\nSigLevel = Required DatabaseOptional\n[core]\nInclude = /etc/pacman.d/mirrorlist\n[extra]\nInclude = /etc/pacman.d/mirrorlist\n",
        encoding="utf-8",
    )
    (root / "etc/os-release").write_text("ID=horneroos\n", encoding="utf-8")
    (root / "etc/passwd").write_text("ana:x:1000:1000::/home/ana:/usr/bin/zsh\n", encoding="utf-8")
    (root / "home/ana").mkdir(parents=True)
    (root / "etc/xdg/xfce4").mkdir(parents=True)
    (root / "etc/xdg/xfce4/helpers.rc").write_text("TerminalEmulator=kitty\n", encoding="utf-8")
    return root


def _selection(**overrides):
    sel = dict(plan_mod.DEFAULT_SELECTION)
    sel.update(overrides)
    return sel


def test_allowlist_covers_all_9_kernels_2_providers_and_7_perf_profiles():
    assert set(ALLOWLIST["kernelProviders"]) == {"arch-official", "cachyos"}
    assert set(ALLOWLIST["kernels"]) == {
        "linux",
        "linux-lts",
        "linux-zen",
        "linux-hardened",
        "linux-cachyos",
        "linux-cachyos-lts",
        "linux-cachyos-bore",
        "linux-cachyos-hardened",
        "linux-cachyos-eac",
    }
    assert set(ALLOWLIST["performanceProfiles"]) == {
        "balanced",
        "performance",
        "development",
        "studio",
        "gaming",
        "competitive-gaming",
        "battery",
    }
    assert set(ALLOWLIST["gamingLaunchers"]) == {
        "steam",
        "lutris",
        "heroic-games-launcher",
        "epic-games-launcher",
    }


@pytest.mark.skipif(
    not (M2_HORNERO / "editions/catalogue.yaml").is_file(),
    reason="M2 hornero worktree not present",
)
def test_m2_catalogue_parity_and_composable_render(tmp_path):
    catalogue = yaml.safe_load((M2_HORNERO / "editions/catalogue.yaml").read_text(encoding="utf-8"))
    assert set(ALLOWLIST["kernelProviders"]) == set(catalogue["kernelProviders"])
    assert set(ALLOWLIST["kernels"]) == set(catalogue["kernels"])
    assert set(ALLOWLIST["performanceProfiles"]) == set(catalogue["performanceProfiles"])

    written = renderer_mod.render_composable_choosers(tmp_path, catalogue)
    assert set(written) == {
        "packagechooser-kernel.conf",
        "packagechooser-bootloader.conf",
        "packagechooser-capabilities.conf",
        "packagechooser-performance.conf",
    }
    kernels_conf = yaml.safe_load((tmp_path / "packagechooser-kernel.conf").read_text(encoding="utf-8"))
    assert [i["id"] for i in kernels_conf["items"]] == list(catalogue["kernels"])
    perf_conf = yaml.safe_load((tmp_path / "packagechooser-performance.conf").read_text(encoding="utf-8"))
    assert [i["id"] for i in perf_conf["items"]] == list(catalogue["performanceProfiles"])
    assert perf_conf["default"] == "balanced"

    plan = inst_plan_mod.build_plan(
        catalogue,
        {
            "edition": "gaming",
            "kernelProvider": "cachyos",
            "kernels": ["linux-cachyos-eac", "linux-lts"],
            "primaryKernel": "linux-cachyos-eac",
            "fallbackKernel": "linux-lts",
            "performanceProfile": "competitive-gaming",
            "bootloader": "grub",
            "eacMode": "eac-ready",
            "firmware": "uefi",
            "capabilities": ["bluetooth"],
            "gamingLaunchers": ["steam", "heroic-games-launcher", "epic-games-launcher"],
            "proprietaryConsent": True,
        },
    )
    assert plan["requiredProviders"] == ["cachyos", "arch-official"]
    assert plan["repositoryLevels"] == [1, 2]
    assert plan["eacBoot"]["isolatedEspPath"] == "/boot/EFI/hornero-eac/systemd-bootx64.efi"
    assert plan["performanceConfig"]["scxScheduler"] == "scx_flash"
    assert plan["espRecommendedMiB"] >= 1024


@pytest.mark.parametrize(
    ("overrides", "expected_fragment"),
    [
        ({"kernelProvider": "arch-official", "primaryKernel": "linux-cachyos"}, "cannot install CachyOS"),
        ({"performanceProfile": "turbo-max"}, "Unknown performance profile"),
        ({"eacMode": "eac-ready", "firmware": "bios", "primaryKernel": "linux-cachyos-eac"}, "requires UEFI"),
        ({"eacMode": "eac-ready", "firmware": "uefi", "primaryKernel": "linux"}, "requires linux-cachyos-eac"),
        ({"eacMode": "eac-ready", "firmware": "uefi", "primaryKernel": "linux-cachyos-eac", "offline": True}, "Offline"),
        ({"offline": True, "primaryKernel": "linux-cachyos"}, "Offline installation"),
        ({"gamingLaunchers": ["epic-games-launcher"], "proprietaryConsent": False}, "proprietary consent"),
        ({"gamingLaunchers": ["steam"], "proprietaryConsent": False}, "proprietary consent"),
        ({"gamingLaunchers": ["steam"], "proprietaryConsent": True, "offline": True}, "Offline installation"),
    ],
)
def test_m3_gates_reject_invalid_selections(overrides, expected_fragment):
    errors = plan_mod.validate_selection(_selection(**overrides), ALLOWLIST)
    assert any(expected_fragment in e for e in errors), errors


def test_cachyos_repo_config_preserves_siglevel_and_arch_priority(tmp_path):
    root = _base_target(tmp_path)
    plan = plan_mod.build_plan(
        _selection(kernelProvider="cachyos", primaryKernel="linux-cachyos", fallbackKernel="linux-lts"),
        ALLOWLIST,
    )
    calls = []
    assert choices_mod.configure_cachyos_repo(root, plan, ALLOWLIST, runner=lambda argv: calls.append(argv) or 0) is True
    dropin = (root / "etc/pacman.d/hornero-cachyos.conf").read_text(encoding="utf-8")
    assert "[cachyos]" in dropin
    assert "SigLevel = Required DatabaseOptional" in dropin
    assert "TrustAll" not in dropin and "Never" not in dropin
    pacman_conf = (root / "etc/pacman.conf").read_text(encoding="utf-8")
    # CachyOS include is placed AFTER Arch [core]/[extra] so userspace is never replaced.
    assert pacman_conf.index("[extra]") < pacman_conf.index("Include = /etc/pacman.d/hornero-cachyos.conf")
    assert any("F3B607488DB35A47" in cmd for cmd in calls)


def test_performance_profile_enforces_single_scheduler_exclusivity(tmp_path):
    root = _base_target(tmp_path)
    (root / "usr/lib/systemd/system/scx_loader.service").write_text("[Unit]\n", encoding="utf-8")
    wants = root / "etc/systemd/system/multi-user.target.wants"
    (wants / "auto-cpufreq.service").symlink_to("/usr/lib/systemd/system/auto-cpufreq.service")
    (wants / "ananicy-cpp.service").symlink_to("/usr/lib/systemd/system/ananicy-cpp.service")

    plan = plan_mod.build_plan(_selection(performanceProfile="gaming"), ALLOWLIST)
    calls = []
    res = choices_mod.apply_performance_profile(root, plan, ALLOWLIST, runner=lambda argv: calls.append(argv) or 0)
    assert res["profile"] == "gaming"
    assert res["scxScheduler"] == "scx_lavd"
    assert not (wants / "auto-cpufreq.service").exists()
    assert not (wants / "ananicy-cpp.service").exists()
    assert (wants / "scx_loader.service").is_symlink()
    assert 'default_sched = "scx_lavd"' in (root / "etc/scx_loader.toml").read_text(encoding="utf-8")
    assert json.loads((root / "etc/hornero/performance-profile.json").read_text(encoding="utf-8"))["profile"] == "gaming"


def test_eac_boot_entry_isolated_no_resign_and_preserves_grub_windows(tmp_path):
    root = _base_target(tmp_path)
    signed_src = root / "usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed"
    signed_src.write_bytes(b"UPSTREAM-SIGNED-PE-BYTES")
    # Existing BOOTX64.EFI, GRUB, and Windows Boot Manager must stay untouched.
    (root / "boot/EFI/BOOT").mkdir(parents=True)
    (root / "boot/EFI/BOOT/BOOTX64.EFI").write_bytes(b"ORIGINAL-BOOTX64")
    (root / "boot/EFI/Microsoft/Boot").mkdir(parents=True)
    (root / "boot/EFI/Microsoft/Boot/bootmgfw.efi").write_bytes(b"WINDOWS-BOOTMGR")
    (root / "boot/grub/grub.cfg").write_text(
        "menuentry 'HorneroOS, on linux-lts' { linux /vmlinuz-linux-lts }\n"
        "menuentry 'HorneroOS, on linux-cachyos-eac' { linux /vmlinuz-linux-cachyos-eac }\n",
        encoding="utf-8",
    )
    (root / "boot/grub/grubenv").write_text("saved_entry=HorneroOS, on linux-cachyos-eac\n", encoding="utf-8")
    (root / "etc/default/grub").write_text('GRUB_CMDLINE_LINUX_DEFAULT="quiet rd.luks.name=abc=root root=/dev/mapper/root"\n', encoding="utf-8")
    (root / "boot/vmlinuz-linux-cachyos-eac").write_bytes(b"eac-kernel")
    (root / "boot/initramfs-linux-cachyos-eac.img").write_bytes(b"eac-initramfs")
    (root / "boot/initramfs-linux-cachyos-eac-fallback.img").write_bytes(b"eac-fallback")
    (root / "boot/vmlinuz-linux-lts").write_bytes(b"lts-kernel")
    (root / "boot/initramfs-linux-lts.img").write_bytes(b"lts-initramfs")
    (root / "boot/initramfs-linux-lts-fallback.img").write_bytes(b"lts-fallback")

    plan = plan_mod.build_plan(
        _selection(
            kernelProvider="cachyos",
            primaryKernel="linux-cachyos-eac",
            fallbackKernel="linux-lts",
            performanceProfile="competitive-gaming",
            bootloader="grub",
            eacMode="eac-ready",
            firmware="uefi",
            gamingLaunchers=["heroic-games-launcher", "epic-games-launcher"],
            proprietaryConsent=True,
        ),
        ALLOWLIST,
    )
    choices_mod.apply_performance_profile(root, plan, ALLOWLIST, runner=lambda _argv: 0)
    eac_info = choices_mod.apply_eac_boot_entry(root, plan, register_nvram=False)
    assert eac_info["isolatedEspPath"] == "/boot/EFI/hornero-eac/systemd-bootx64.efi"
    assert (root / "boot/EFI/hornero-eac/systemd-bootx64.efi").read_bytes() == b"UPSTREAM-SIGNED-PE-BYTES"
    assert (root / "boot/EFI/BOOT/BOOTX64.EFI").read_bytes() == b"ORIGINAL-BOOTX64"
    assert (root / "boot/EFI/Microsoft/Boot/bootmgfw.efi").read_bytes() == b"WINDOWS-BOOTMGR"
    entry_text = (root / "boot/loader/entries/hornero-competitive-gaming-eac.conf").read_text(encoding="utf-8")
    assert "vmlinuz-linux-cachyos-eac" in entry_text
    assert "rd.luks.name=abc=root" in entry_text

    # verify_install passes cleanly on this complete EAC + GRUB target.
    assert verify_mod.verify_install(root, plan=plan) == []

    # Writing installation plan + seeding user defaults queues opted-in deferred launchers only.
    plan_mod.write_plan(root, plan)
    defaults_mod.configure_user_defaults(root, profiles_path=CALAMARES / "modules/hornero-workstation-profiles.json")
    queue = json.loads((root / "home/ana/.config/hornero/store-onboarding-queue.json").read_text(encoding="utf-8"))
    assert queue["items"] == [
        {"id": "heroic-games-launcher", "backend": "flatpak"},
        {"id": "epic-games-launcher", "backend": "guided"},
    ]

    # Fail-closed check: sbctl auto-sign DB containing EAC artifact must fail both apply and verify.
    (root / "etc/sbctl").mkdir(parents=True)
    (root / "etc/sbctl/files.db").write_text('{"/boot/EFI/hornero-eac/systemd-bootx64.efi": {}}\n', encoding="utf-8")
    with pytest.raises(RuntimeError, match="no-resign"):
        choices_mod.apply_eac_boot_entry(root, plan, register_nvram=False)
    problems = verify_mod.verify_install(root, plan=plan)
    assert any("no-resign" in p for p in problems)
