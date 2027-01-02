#!/usr/bin/env python3
"""Validate a system selection and write the installation plan.

The selection arrives as a JSON file owned by the invoking user (root in
the installer; mode 0600 enforced) written by the installer launcher (or
the HorneroSystem Calamares page) at /run/hornero-installer/system-selection.json.
When the file is absent or empty this job is a no-op, so an untouched
install produces exactly the current default result.

A present selection is validated against system-allowlist.yaml:
unknown kernels, incompatible kernel providers, a fallback equal to the
primary kernel, BIOS + systemd-boot or EAC mode, a swap partition + LUKS,
disabling a mandatory service, an unknown performance profile or theme,
missing proprietary launcher consent, or extra/CachyOS kernels while
offline all fail before any package transaction with an actionable
message. The validated plan is written to
<root>/usr/lib/hornero/installation-plan.json (the file verify-install.py
consumes) and the one-shot selection file is removed. Applying the plan
(repos, kernels, performance profile, EAC isolated UEFI entry, services,
GRUB default) is apply-system-choices.py, later in the exec sequence.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
from pathlib import Path

import yaml

DEFAULT_SELECTION_PATH = Path("/run/hornero-installer/system-selection.json")
ALLOWLIST_PATH = Path(__file__).with_name("system-allowlist.yaml")
PLAN_REL = Path("usr/lib/hornero/installation-plan.json")

DEFAULT_SELECTION = {
    "primaryKernel": "linux",
    "fallbackKernel": None,
    "kernelProvider": None,
    "performanceProfile": "balanced",
    "bootloader": "grub",
    "eacMode": "standard",
    "firmware": None,
    "encryption": "none",
    "swap": "none",
    "services": {"bluetooth": True, "timesyncd": True},
    "appearance": {"theme": "hornero-signal-night", "shellPreset": "cockpit"},
    "gamingLaunchers": [],
    "proprietaryConsent": False,
    "offline": False,
}


def load_allowlist(path: Path = ALLOWLIST_PATH) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"system allowlist must be a mapping: {path}")
    return data


def _launcher_consented(selection: dict, launcher_id: str) -> bool:
    if selection.get("proprietaryConsent") is True:
        return True
    consents = selection.get("launcherConsents")
    if isinstance(consents, dict) and consents.get(launcher_id) is True:
        return True
    return False


def validate_selection(selection: dict, allowlist: dict) -> list[str]:
    errors: list[str] = []
    providers = allowlist.get("kernelProviders") or {}
    kernels = allowlist.get("kernels") or {}
    perf_profiles = allowlist.get("performanceProfiles") or {}
    launchers_map = allowlist.get("gamingLaunchers") or {}
    eac_modes = allowlist.get("eacSecureBootModes") or {
        "standard": {"requiresUefi": False},
        "eac-ready": {"requiresUefi": True},
    }

    primary = selection.get("primaryKernel")
    fallback = selection.get("fallbackKernel")
    if primary not in kernels:
        errors.append(
            f"Unknown primary kernel: {primary!r}. Valid kernels: {sorted(kernels)}"
        )
    if fallback is not None:
        if fallback not in kernels:
            errors.append(
                f"Unknown fallback kernel: {fallback!r}. Valid kernels: {sorted(kernels)}"
            )
        elif fallback == primary:
            errors.append("The fallback kernel must differ from the primary kernel.")

    provider = selection.get("kernelProvider")
    if provider is not None:
        if providers and provider not in providers:
            errors.append(
                f"Unknown kernel provider: {provider!r}. Valid providers: {sorted(providers)}"
            )
        elif provider == "arch-official":
            for k in [primary, fallback]:
                if k in kernels and kernels[k].get("provider", "arch-official") != "arch-official":
                    errors.append(
                        f"Kernel provider 'arch-official' cannot install CachyOS kernel {k!r}; "
                        "switch kernel provider to 'cachyos' or pick an Arch kernel."
                    )

    bootloader = selection.get("bootloader")
    if bootloader not in (allowlist.get("bootloaders") or []):
        errors.append(
            f"Bootloader {bootloader!r} is not offered. "
            f"Offered bootloaders: {allowlist.get('bootloaders')}"
        )
    if bootloader == "systemd-boot" and selection.get("firmware") != "uefi":
        errors.append(
            "systemd-boot needs UEFI: this machine did not boot in UEFI "
            "mode (firmware is not 'uefi'). Choose GRUB or reboot the "
            "installer in UEFI mode. Nothing has been written yet."
        )

    perf_profile = selection.get("performanceProfile", "balanced")
    if perf_profile is not None and perf_profiles and perf_profile not in perf_profiles:
        errors.append(
            f"Unknown performance profile: {perf_profile!r}. "
            f"Valid profiles: {sorted(perf_profiles)}"
        )

    eac_mode = selection.get("eacMode", "standard")
    if eac_mode not in eac_modes:
        errors.append(
            f"Unknown EAC / Secure Boot mode: {eac_mode!r}. "
            f"Valid modes: {sorted(eac_modes)}"
        )
    elif eac_mode == "eac-ready":
        if selection.get("firmware") != "uefi":
            errors.append(
                "Competitive Gaming / EAC Linux v2 mode requires UEFI firmware; "
                "legacy BIOS mode is unsupported."
            )
        if selection.get("offline"):
            errors.append(
                "Offline installation cannot enable Competitive Gaming / EAC Linux v2 mode; "
                "reconnect to fetch upstream-signed CachyOS EAC packages."
            )
        selected = [k for k in (primary, fallback) if k]
        if "linux-cachyos-eac" not in selected:
            errors.append(
                "Competitive Gaming / EAC Linux v2 mode requires linux-cachyos-eac "
                "as primary or fallback kernel."
            )

    launchers = selection.get("gamingLaunchers") or []
    if not isinstance(launchers, list):
        errors.append("gamingLaunchers must be a list of launcher IDs.")
    else:
        for launcher_id in launchers:
            if launcher_id not in launchers_map:
                errors.append(
                    f"Unknown gaming launcher: {launcher_id!r}. "
                    f"Valid launchers: {sorted(launchers_map)}"
                )
                continue
            spec = launchers_map[launcher_id]
            if spec.get("requiresConsent") and not _launcher_consented(selection, launcher_id):
                errors.append(
                    f"Proprietary launcher {spec.get('title', launcher_id)!r} requires explicit proprietary consent."
                )
            if selection.get("offline") and spec.get("packages"):
                errors.append(
                    f"Offline installation cannot install online launcher {spec.get('title', launcher_id)!r}; "
                    "deselect it or connect to the internet."
                )

    swap = selection.get("swap")
    if swap not in (allowlist.get("swapChoices") or []):
        errors.append(
            f"Swap choice {swap!r} is not offered: use 'none', 'file' or "
            "'partition' (hibernation-sized swap is not offered: the "
            "mkinitcpio openswap hook is not pinned in the catalogue)."
        )
    if selection.get("encryption") not in (None, "none", "luks"):
        errors.append(f"Unknown encryption mode: {selection.get('encryption')!r}")
    if swap == "partition" and selection.get("encryption") == "luks":
        errors.append(
            "A swap partition is only offered without LUKS: with LUKS it "
            "needs the mkinitcpio openswap hook, which is not pinned in "
            "the Hornero catalogue. Choose swap 'file' or 'none', or "
            "disable LUKS encryption."
        )
    services = selection.get("services") or {}
    optional = allowlist.get("optionalServices") or {}
    for name, enabled in services.items():
        if name not in optional:
            errors.append(
                f"Service {name!r} cannot be toggled. Optional services: "
                f"{sorted(optional)}; NetworkManager and SDDM are always enabled."
            )
        elif not isinstance(enabled, bool):
            errors.append(f"Service {name!r} selection must be true or false.")
    appearance = selection.get("appearance") or {}
    if appearance.get("theme") not in (allowlist.get("themes") or []):
        errors.append(
            f"Theme {appearance.get('theme')!r} is not available. "
            f"Available themes: {allowlist.get('themes')}"
        )
    if appearance.get("shellPreset") not in (allowlist.get("shellPresets") or []):
        errors.append(
            f"Shell preset {appearance.get('shellPreset')!r} is not available. "
            f"Available presets: {allowlist.get('shellPresets')}"
        )
    personality = appearance.get("personality")
    personalities = allowlist.get("personalities") or []
    if personality is not None and personalities and personality not in personalities:
        errors.append(
            f"Visual personality {personality!r} is not available. "
            f"Available personalities: {personalities}"
        )
    starter_nest = appearance.get("starterNest")
    starter_nests = allowlist.get("starterNests") or {}
    if starter_nest is not None and starter_nests and starter_nest not in starter_nests:
        errors.append(
            f"Starter Hornero Nest {starter_nest!r} is not available. "
            f"Available nests: {sorted(starter_nests)}"
        )

    edition = selection.get("edition")
    editions_map = allowlist.get("editions") or {}
    if edition is not None and editions_map:
        if edition not in editions_map:
            errors.append(
                f"Unknown edition: {edition!r}. Valid editions: {sorted(editions_map)}"
            )
        elif editions_map[edition].get("maturity") == "planned":
            errors.append(
                f"Edition {edition!r} is marked 'planned' in the Hornero catalogue and cannot be installed yet."
            )

    compositor = selection.get("compositor")
    compositors_map = allowlist.get("compositors") or {}
    if compositor is not None and compositors_map:
        if compositor not in compositors_map:
            errors.append(
                f"Unknown Wayland compositor: {compositor!r}. Valid compositors: {sorted(compositors_map)}"
            )
        elif compositors_map[compositor].get("maturity") == "planned":
            errors.append(
                f"Wayland compositor {compositor!r} is marked 'planned' and cannot be installed yet."
            )

    ext_profiles = selection.get("extensionProfiles")
    ext_map = allowlist.get("extensionProfiles") or {}
    if ext_profiles is not None:
        if not isinstance(ext_profiles, list):
            errors.append("extensionProfiles must be a list of extension profile IDs.")
        elif ext_map:
            target_edition = edition or "desktop"
            for ext_id in ext_profiles:
                if ext_id not in ext_map:
                    errors.append(
                        f"Unknown extension profile: {ext_id!r}. Valid profiles: {sorted(ext_map)}"
                    )
                else:
                    compat = ext_map[ext_id].get("compatibleEditions") or []
                    if compat and target_edition not in compat:
                        errors.append(
                            f"Extension profile {ext_id!r} is not compatible with edition {target_edition!r}."
                        )

    ws_profiles = selection.get("workstationProfiles")
    ws_allowed = allowlist.get("workstationProfiles") or []
    if ws_profiles is not None:
        if not isinstance(ws_profiles, list):
            errors.append("workstationProfiles must be a list of workstation profile IDs.")
        elif ws_allowed:
            for ws_id in ws_profiles:
                if ws_id not in ws_allowed:
                    errors.append(
                        f"Unknown workstation profile: {ws_id!r}. Valid profiles: {ws_allowed}"
                    )

    if selection.get("offline"):
        if primary != "linux" or fallback is not None:
            errors.append(
                "Offline installation only carries the default 'linux' kernel "
                "from the local repository; reconnect or keep the default kernel."
            )
    return errors


def selected_kernels(selection: dict) -> list[str]:
    kernels = [selection["primaryKernel"]]
    if selection.get("fallbackKernel"):
        kernels.append(selection["fallbackKernel"])
    return kernels


def kernel_packages(selection: dict, allowlist: dict, *, dkms: bool = False) -> list[str]:
    """Kernel packages in primary-first order.

    Headers are added whenever more than one kernel is installed, whenever
    any DKMS package is selected, or whenever a CachyOS kernel is chosen,
    so single-kernel default Arch non-DKMS installs stay unchanged.
    """
    kernels = selected_kernels(selection)
    entries = allowlist["kernels"]
    packages: list[str] = []
    for kernel in kernels:
        packages.append(entries[kernel]["package"])
    needs_headers = (
        len(kernels) > 1
        or dkms
        or bool(selection.get("dkms"))
        or any(entries[k].get("provider") == "cachyos" for k in kernels)
    )
    if needs_headers:
        for kernel in kernels:
            headers = entries[kernel].get("headers")
            if headers:
                packages.append(headers)
    return packages


def transform_packages(edition_packages: list[str], selection: dict, allowlist: dict) -> list[str]:
    """Edition packages with the kernel set replaced exactly once."""
    kernel_ids = set(allowlist["kernels"])
    kernel_pkgs = {
        entry["package"] for entry in allowlist["kernels"].values()
    } | {entry["headers"] for entry in allowlist["kernels"].values() if entry.get("headers")}
    replacement = kernel_packages(selection, allowlist)
    output: list[str] = []
    inserted = False
    for package in edition_packages:
        if package in kernel_pkgs:
            if not inserted:
                output.extend(replacement)
                inserted = True
            continue
        if package not in output:
            output.append(package)
    if not inserted:
        output = replacement + output
    assert kernel_ids
    return output


def esp_recommended_mib(selection: dict, allowlist: dict) -> int:
    """ESP size for the selected bootloader: catalogue base + per-kernel."""
    kernels = selected_kernels(selection)
    if selection.get("bootloader") == "systemd-boot":
        base = int(allowlist.get("systemdBootEspMiB", 1024))
        per_kernel = int(allowlist.get("systemdBootPerKernelMiB", 256))
    else:
        base = int(allowlist.get("grubEspMiB", 512))
        per_kernel = int(allowlist.get("grubPerKernelMiB", 256))
    esp = base + per_kernel * (len(kernels) - 1)
    if selection.get("eacMode") == "eac-ready":
        eac_min = int((allowlist.get("eacSecureBootModes") or {}).get("eac-ready", {}).get("espMinMiB", 1024))
        esp = max(esp, eac_min)
    return esp


def build_plan(selection: dict, allowlist: dict) -> dict:
    errors = validate_selection(selection, allowlist)
    if errors:
        raise ValueError("; ".join(errors))
    kernels = selected_kernels(selection)
    kernels_map = allowlist["kernels"]
    services_cfg = selection.get("services") or {}
    enabled_units = [
        allowlist["optionalServices"][name]["unit"]
        for name, enabled in services_cfg.items()
        if enabled
    ]

    eac_mode = selection.get("eacMode", "standard")
    eac_ready = eac_mode == "eac-ready"
    eac_spec = (allowlist.get("eacSecureBootModes") or {}).get("eac-ready") or {}

    packages = kernel_packages(selection, allowlist)
    if eac_ready:
        for pkg in eac_spec.get("signedBootPackages") or ("cachyos-eac-signing-key", "systemd-boot-cachyos-signed"):
            if pkg not in packages:
                packages.append(pkg)

    launchers_map = allowlist.get("gamingLaunchers") or {}
    launchers = list(dict.fromkeys(selection.get("gamingLaunchers") or []))
    deferred_apps: list[dict[str, str]] = []
    for launcher_id in launchers:
        spec = launchers_map[launcher_id]
        for pkg in spec.get("packages") or []:
            if pkg not in packages:
                packages.append(pkg)
        if spec.get("deferredBackend"):
            deferred_apps.append({"id": launcher_id, "backend": str(spec["deferredBackend"])})

    required_providers = list(
        dict.fromkeys(
            kernels_map[k].get("provider", "arch-official") for k in kernels
        )
    )
    if eac_ready and "cachyos" not in required_providers:
        required_providers.append("cachyos")

    provider_choice = selection.get("kernelProvider") or (
        "cachyos" if "cachyos" in required_providers else "arch-official"
    )

    perf_id = selection.get("performanceProfile") or "balanced"
    perf_map = allowlist.get("performanceProfiles") or {}
    perf_entry = perf_map.get(perf_id) or {}

    if selection.get("developerCapability") is True:
        for dev_pkg in ("base-devel", "git", "gdb", "strace", "podman", "distrobox"):
            if dev_pkg not in packages:
                packages.append(dev_pkg)

    plan_selection = {
        "kernelProvider": provider_choice,
        "kernels": kernels,
        "primaryKernel": selection["primaryKernel"],
        "fallbackKernel": selection.get("fallbackKernel"),
        "performanceProfile": perf_id,
        "bootloader": selection.get("bootloader", "grub"),
        "eacMode": eac_mode,
        "firmware": selection.get("firmware"),
        "encryption": selection.get("encryption", "none"),
        "swap": selection.get("swap", "none"),
        "services": dict(services_cfg),
        "appearance": dict(selection.get("appearance") or {}),
        "gamingLaunchers": launchers,
        "proprietaryConsent": bool(selection.get("proprietaryConsent", False)),
        "offline": bool(selection.get("offline", False)),
    }
    if selection.get("edition") is not None:
        plan_selection["edition"] = selection["edition"]
    if selection.get("compositor") is not None:
        plan_selection["compositor"] = selection["compositor"]
    if selection.get("developerCapability") is not None:
        plan_selection["developerCapability"] = bool(selection["developerCapability"])
    if selection.get("snapshots") is not None:
        plan_selection["snapshots"] = bool(selection["snapshots"])
    if selection.get("extensionProfiles") is not None:
        plan_selection["extensionProfiles"] = list(dict.fromkeys(selection["extensionProfiles"]))
    if selection.get("workstationProfiles") is not None:
        plan_selection["workstationProfiles"] = list(dict.fromkeys(selection["workstationProfiles"]))

    plan = {
        "schemaVersion": 1,
        "selection": plan_selection,
        "packages": packages,
        "services": enabled_units,
        "requiredProviders": required_providers,
        "espRecommendedMiB": esp_recommended_mib(selection, allowlist),
    }

    starter_nest = (selection.get("appearance") or {}).get("starterNest")
    starter_nests = allowlist.get("starterNests") or {}
    if starter_nest and starter_nest in starter_nests:
        nest_entry = starter_nests[starter_nest]
        plan["nestConfig"] = {
            "id": starter_nest,
            "personality": (selection.get("appearance") or {}).get("personality") or nest_entry.get("personality", "signal"),
            "appearanceMode": nest_entry.get("appearanceMode", "hornero-signal-night"),
            "layoutPreset": nest_entry.get("layoutPreset", "cockpit"),
            "experienceMode": nest_entry.get("experienceMode", "signal"),
            "recommendedExtensions": list(nest_entry.get("recommendedExtensions") or []),
        }

    ext_profiles = plan_selection.get("extensionProfiles")
    ext_map = allowlist.get("extensionProfiles") or {}
    if ext_profiles:
        entries: list[str] = []
        for ext_id in ext_profiles:
            for eid in (ext_map.get(ext_id) or {}).get("entries") or []:
                if eid not in entries:
                    entries.append(eid)
        plan["extensionConfig"] = {
            "profiles": list(ext_profiles),
            "recommendedEntries": entries,
            "requiresExplicitConsent": True,
            "defaultEnabled": False,
        }
    if perf_map:
        plan["performanceConfig"] = {
            "profile": perf_id,
            "scxScheduler": perf_entry.get("scxScheduler"),
            "powerProfile": perf_entry.get("powerProfile", "balanced"),
            "systemdSlice": perf_entry.get("systemdSlice", "user.slice"),
            "requiresRebootForEac": bool(perf_entry.get("requiresRebootForEac", False)),
        }
    if eac_ready:
        plan["eacBoot"] = {
            "enabled": True,
            "isolatedEspPath": eac_spec.get("isolatedEspPath", "/boot/EFI/hornero-eac/systemd-bootx64.efi"),
            "loaderEntryPath": eac_spec.get("loaderEntryPath", "/boot/loader/entries/hornero-competitive-gaming-eac.conf"),
            "uefiLabel": eac_spec.get("uefiLabel", "HorneroOS Competitive Gaming (EAC Linux v2)"),
            "chainloadGrub": False,
            "sbctlAutosignForbidden": True,
            "preservesBootx64": True,
            "packages": list(eac_spec.get("signedBootPackages") or ("cachyos-eac-signing-key", "systemd-boot-cachyos-signed")),
        }
    if deferred_apps:
        plan["deferredApps"] = deferred_apps
    return plan


def target_encryption(root: Path) -> str:
    """'luks' when the mounted target carries a crypttab, else 'none'."""
    crypttab = root / "etc/crypttab"
    if crypttab.is_file() and not crypttab.is_symlink():
        for line in crypttab.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                return "luks"
    return "none"


def _reject_symlink_components(root: Path, rel: Path) -> None:
    current = root
    for component in rel.parts:
        current = current / component
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"Refusing symlink in installation plan path: {current}")


def write_plan(root: Path, plan: dict) -> Path:
    root = root.resolve()
    _reject_symlink_components(root, PLAN_REL)
    destination = root / PLAN_REL
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.parent.is_symlink():
        raise ValueError(f"Refusing symlink in installation plan path: {destination.parent}")
    destination.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return destination


def apply_system_plan(root: Path, selection_path: Path, allowlist: dict) -> dict | None:
    """Write the plan for a present selection; None when absent (no-op)."""
    if not selection_path.is_file():
        return None
    stat_result = selection_path.stat()
    if stat_result.st_uid != os.geteuid():
        raise ValueError("system selection must be owned by the invoking user")
    if stat_result.st_mode & 0o077:
        raise ValueError("system selection must have mode 0600")
    raw = selection_path.read_text(encoding="utf-8").strip()
    if not raw:
        return None
    selection = dict(DEFAULT_SELECTION)
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("system selection must be a JSON object")
    selection.update(parsed)
    # LUKS is chosen on the partition page, after any system page: the
    # mounted target is the ground truth for the swap-partition gate.
    if selection.get("encryption") in (None, "none"):
        selection["encryption"] = target_encryption(root)
    plan = build_plan(selection, allowlist)
    # Fail before the package transaction (not at verify-install,
    # after the bootloader) when the plan cannot fit the ESP the
    # partition step already created (multi-kernel GRUB, systemd-boot,
    # or EAC Secure Boot layout).
    if (
        len(plan["selection"]["kernels"]) > 1
        or plan["selection"]["bootloader"] == "systemd-boot"
        or plan["selection"].get("eacMode") == "eac-ready"
    ):
        boot_dir = root / "boot"
        if boot_dir.is_dir():
            boot_mib = shutil.disk_usage(boot_dir).total // (1024 * 1024)
            if boot_mib < int(plan["espRecommendedMiB"]):
                raise ValueError(
                    f"boot filesystem is {boot_mib} MiB but this selection "
                    f"needs {plan['espRecommendedMiB']} MiB; choose GRUB/a "
                    "single kernel or partition manually with a larger ESP"
                )
    write_plan(root, plan)
    selection_path.unlink(missing_ok=True)
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="installed target root")
    parser.add_argument("--selection", type=Path, default=DEFAULT_SELECTION_PATH)
    parser.add_argument("--allowlist", type=Path, default=ALLOWLIST_PATH)
    args = parser.parse_args()
    try:
        plan = apply_system_plan(args.root, args.selection, load_allowlist(args.allowlist))
    except (ValueError, json.JSONDecodeError) as error:
        print(f"apply-system-plan: {error}", file=sys.stderr)
        return 1
    if plan is None:
        print("apply-system-plan: no system selection; keeping the default installation")
    else:
        print(f"apply-system-plan: wrote plan for kernels {plan['selection']['kernels']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
