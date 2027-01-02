"""M3-Expansion tests: progressive disclosure, nests, personalities, extensions, hardware recommendations, and Epic/Fortnite catalog sync."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CALAMARES = ROOT / "image/calamares"
VIEWMODULE = CALAMARES / "viewmodules/hornerosystem"
M2_HORNERO = ROOT.parent.parent / "hornero-perf" / "hornero"
M2_CONFIG = ROOT.parent.parent / "hornero-perf" / "config"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


plan_mod = _load("apply_system_plan_exp", CALAMARES / "apply-system-plan.py")
choices_mod = _load("apply_system_choices_exp", CALAMARES / "apply-system-choices.py")
defaults_mod = _load("configure_user_defaults_exp", CALAMARES / "configure-user-defaults.py")
probe_mod = _load("probe_gpu_exp", CALAMARES / "probe-gpu.py")
verify_mod = _load("verify_install_exp", CALAMARES / "verify-install.py")
ALLOWLIST = plan_mod.load_allowlist()


def _selection(**overrides):
    sel = dict(plan_mod.DEFAULT_SELECTION)
    sel.update(overrides)
    return sel


def _base_target(tmp_path: Path) -> Path:
    root = tmp_path / "target"
    (root / "etc/pacman.d").mkdir(parents=True)
    (root / "etc/default").mkdir(parents=True)
    (root / "etc/systemd/system/multi-user.target.wants").mkdir(parents=True)
    (root / "usr/lib/systemd/system").mkdir(parents=True)
    (root / "usr/lib/hornero").mkdir(parents=True)
    (root / "boot/grub").mkdir(parents=True)
    (root / "etc/os-release").write_text("ID=horneroos\n", encoding="utf-8")
    (root / "etc/passwd").write_text("ana:x:1000:1000::/home/ana:/usr/bin/zsh\n", encoding="utf-8")
    (root / "home/ana").mkdir(parents=True)
    (root / "etc/xdg/xfce4").mkdir(parents=True)
    (root / "etc/xdg/xfce4/helpers.rc").write_text("TerminalEmulator=witty\n", encoding="utf-8")
    return root


def test_hornerosystem_conf_matches_expansion_allowlist():
    conf = yaml.safe_load((CALAMARES / "modules/hornerosystem.conf").read_text(encoding="utf-8"))
    assert conf["editions"] == list(ALLOWLIST["editions"])
    assert conf["compositors"] == [
        k for k, v in ALLOWLIST["compositors"].items() if v.get("maturity") != "planned"
    ]
    assert conf["personalities"] == list(ALLOWLIST["personalities"])
    assert conf["starterNests"] == list(ALLOWLIST["starterNests"])
    assert conf["extensionProfiles"] == list(ALLOWLIST["extensionProfiles"])
    assert conf["workstationProfiles"] == list(ALLOWLIST["workstationProfiles"])


def test_cpp_progressive_disclosure_accessibility_and_bilingual_present():
    page = (VIEWMODULE / "HorneroSystemPage.cpp").read_text(encoding="utf-8")
    config = (VIEWMODULE / "HorneroSystemConfig.cpp").read_text(encoding="utf-8")
    assert "theme" not in page.lower()
    assert "suspend" not in page and "hibernat" in page.lower()
    assert "m_advancedToggle" in page
    assert "m_advancedPanel->setVisible( false )" in page
    assert "setAccessibleName" in page
    assert "setAccessibleDescription" in page
    assert "setBuddy" in page
    assert "QLocale::Spanish" in page
    assert "m_applyRecommendation" in page
    assert "cpuIsaLevel" in config
    assert "hasTpm2" in config
    assert "secureBootStatus" in config
    assert "podman, distrobox" in page
    profiles_doc = json.loads((CALAMARES / "modules/hornero-workstation-profiles.json").read_text(encoding="utf-8"))
    for profile in profiles_doc["profiles"]:
        assert f'QStringLiteral( "{profile["id"]}" )' in page, profile["id"]


@pytest.mark.skipif(
    not (M2_CONFIG / "profiles/nests").is_dir(),
    reason="HorneroOS/config nests directory not present",
)
def test_starter_nests_match_config_nests():
    nest_files = {
        p.stem for p in (M2_CONFIG / "profiles/nests").glob("*.json") if p.name != "nest.schema.json"
    }
    assert set(ALLOWLIST["starterNests"]) == nest_files
    for nest_id, entry in ALLOWLIST["starterNests"].items():
        canonical = json.loads((M2_CONFIG / "profiles/nests" / f"{nest_id}.json").read_text(encoding="utf-8"))
        assert entry["personality"] == canonical["personality"]
        assert entry["layoutPreset"] == canonical["layoutPreset"]
        assert entry["experienceMode"] == canonical["experienceMode"]
        assert entry["recommendedExtensions"] == canonical["recommendedExtensions"]


@pytest.mark.skipif(
    not (M2_HORNERO / "editions/extensions-composition.yaml").is_file(),
    reason="M2 extensions-composition.yaml not present",
)
def test_extension_profiles_match_canonical_composition():
    comp = yaml.safe_load((M2_HORNERO / "editions/extensions-composition.yaml").read_text(encoding="utf-8"))
    for ext_id, entry in ALLOWLIST["extensionProfiles"].items():
        canonical = comp["profiles"][ext_id]
        assert entry["packageName"] == canonical["packageName"]
        assert entry["compatibleEditions"] == canonical["compatibleEditions"]
        canonical_ids = [e["id"] for e in canonical["entries"]]
        assert entry["entries"] == canonical_ids


def test_workstation_profiles_include_epic_and_fortnite_strictly_in_proprietary_opt_in():
    doc = json.loads((CALAMARES / "modules/hornero-workstation-profiles.json").read_text(encoding="utf-8"))
    gaming = next(p for p in doc["profiles"] if p["id"] == "gaming")
    assert {"steam", "epic-games-launcher", "fortnite"} <= set(gaming["proprietaryOptIn"])
    assert not (set(gaming["apps"]) & {"steam", "epic-games-launcher", "fortnite"})
    assert not ({d["id"] for d in gaming["deferredApps"]} & {"steam", "epic-games-launcher", "fortnite"})


@pytest.mark.parametrize(
    ("overrides", "expected_fragment"),
    [
        ({"edition": "server"}, "planned"),
        ({"edition": "agents"}, "planned"),
        ({"compositor": "labwc"}, "planned"),
        ({"appearance": {"theme": "hornero-signal-night", "shellPreset": "cockpit", "personality": "vaporwave"}}, "personality"),
        ({"appearance": {"theme": "hornero-signal-night", "shellPreset": "cockpit", "starterNest": "unknown-nest"}}, "Hornero Nest"),
        ({"edition": "desktop", "extensionProfiles": ["gaming"]}, "not compatible with edition"),
        ({"workstationProfiles": ["nonexistent-bundle"]}, "Unknown workstation profile"),
    ],
)
def test_expansion_validation_rejects_invalid_or_planned_choices(overrides, expected_fragment):
    errors = plan_mod.validate_selection(_selection(**overrides), ALLOWLIST)
    assert any(expected_fragment in e for e in errors), errors


def test_full_expansion_plan_seeds_nest_extensions_dev_and_verifies_snapper(tmp_path):
    root = _base_target(tmp_path)
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/bin/snapper").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / "etc/fstab").write_text(
        "/dev/sda2 / btrfs defaults 0 0\n/dev/sda2 /.snapshots btrfs subvol=/@snapshots 0 0\n",
        encoding="utf-8",
    )
    (root / "etc/snapper/configs").mkdir(parents=True)
    (root / "etc/snapper/configs/root").write_text('SUBVOLUME="/"\n', encoding="utf-8")
    (root / "etc/conf.d").mkdir(parents=True)
    (root / "etc/conf.d/snapper").write_text('SNAPPER_CONFIGS="root"\n', encoding="utf-8")
    (root / "boot/vmlinuz-linux").write_bytes(b"vmlinuz")
    (root / "boot/initramfs-linux.img").write_bytes(b"initramfs")
    (root / "boot/initramfs-linux-fallback.img").write_bytes(b"fallback")
    (root / "boot/grub/grub.cfg").write_text("menuentry 'Hornero' { linux /vmlinuz-linux }\n", encoding="utf-8")
    (root / "etc/pacman.conf").write_text("[core]\nSigLevel = Required DatabaseOptional\n", encoding="utf-8")

    selection = _selection(
        edition="gaming",
        compositor="niri",
        developerCapability=True,
        snapshots=True,
        performanceProfile="gaming",
        appearance={
            "theme": "hornero-signal-night",
            "shellPreset": "cockpit",
            "personality": "arcade",
            "starterNest": "gaming",
        },
        extensionProfiles=["base-graphical", "gaming", "developer"],
        workstationProfiles=["gaming", "software-development"],
        gamingLaunchers=["heroic-games-launcher", "epic-games-launcher"],
        proprietaryConsent=True,
    )
    plan = plan_mod.build_plan(selection, ALLOWLIST)
    assert {"base-devel", "git", "gdb", "strace", "podman", "distrobox"} <= set(plan["packages"])
    assert plan["nestConfig"]["id"] == "gaming"
    assert plan["nestConfig"]["personality"] == "arcade"
    assert plan["extensionConfig"]["requiresExplicitConsent"] is True
    assert plan["extensionConfig"]["defaultEnabled"] is False
    assert "hornero-gaming-hud" in plan["extensionConfig"]["recommendedEntries"]
    assert "hornero-git-board" in plan["extensionConfig"]["recommendedEntries"]

    plan_mod.write_plan(root, plan)
    calls = []
    res = choices_mod.apply_system_choices(
        root, ALLOWLIST, runner=lambda argv: calls.append(argv) or 0, offline=False
    )
    assert res["developerPackages"] == ["base-devel", "git", "gdb", "strace", "podman", "distrobox"]
    assert any("base-devel" in cmd and "podman" in cmd and "distrobox" in cmd for cmd in calls)

    defaults_mod.configure_user_defaults(root, profiles_path=CALAMARES / "modules/hornero-workstation-profiles.json")

    appearance = json.loads((root / "home/ana/.config/hornero/appearance.json").read_text(encoding="utf-8"))
    assert appearance["personality"] == "arcade"
    assert appearance["starterNest"] == "gaming"

    nest = json.loads((root / "home/ana/.config/hornero/nest-selection.json").read_text(encoding="utf-8"))
    assert nest["id"] == "gaming"
    assert nest["layoutPreset"] == "cockpit-clear"

    ext = json.loads((root / "home/ana/.config/hornero/extension-selection.json").read_text(encoding="utf-8"))
    assert ext["requiresExplicitConsent"] is True
    assert ext["defaultEnabled"] is False
    assert "hornero-game-library" in ext["recommendedEntries"]

    queue = json.loads((root / "home/ana/.config/hornero/store-onboarding-queue.json").read_text(encoding="utf-8"))
    queued_ids = [item["id"] for item in queue["items"]]
    assert "heroic-games-launcher" in queued_ids
    assert "epic-games-launcher" in queued_ids
    assert "fortnite" not in queued_ids
    assert "steam" not in queued_ids

    # Boot trial unit + hook must be provisioned and enabled for verify_install to pass.
    wants = root / "etc/systemd/system/graphical.target.wants"
    assert (wants / "hornero-boot-confirm.service").is_symlink()
    assert verify_mod.verify_install(root, plan=plan) == []


def test_hardware_probe_isa_tpm_and_recommendations(tmp_path):
    (tmp_path / "sys/firmware/efi/efivars").mkdir(parents=True)
    (tmp_path / "dev").mkdir(parents=True)
    (tmp_path / "dev/tpmrm0").write_text("", encoding="utf-8")
    (tmp_path / "proc").mkdir(parents=True)
    (tmp_path / "proc/meminfo").write_text("MemTotal:       32768000 kB\n", encoding="utf-8")
    cpuinfo = "vendor_id\t: AuthenticAMD\nflags\t\t: fpu avx avx2 bmi1 bmi2 f16c fma movbe xsave\n"
    lspci = "01:00.0 VGA compatible controller [0300]: NVIDIA Corporation [10de:2c02]\n"

    hw = probe_mod.probe_hardware(lspci_text=lspci, cpuinfo_text=cpuinfo, root=tmp_path)
    assert hw["cpuIsa"] == "x86-64-v3"
    assert hw["tpm2"] is True
    assert hw["firmware"] == "uefi"
    assert hw["vendors"] == ["nvidia"]

    gaming_rec = probe_mod.recommend_system_profile(hw, edition="gaming")
    assert gaming_rec["kernelProvider"] == "cachyos"
    assert gaming_rec["primaryKernel"] == "linux-cachyos"
    assert gaming_rec["fallbackKernel"] == "linux-lts"
    assert gaming_rec["performanceProfile"] == "gaming"
    assert any("NVIDIA" in n for n in gaming_rec["notes"])
