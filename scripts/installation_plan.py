#!/usr/bin/env python3
"""Deterministic installation-plan contract for the composable flow.

The canonical HorneroOS/hornero catalogue and its resolver own every
package list. This module never hard-codes a package list: it only
validates a selection against catalogue maps (`kernelProviders:`,
`kernels:`, `performanceProfiles:`, `bootloaders:`, `capabilities:`)
when the catalogue provides them, computes the ESP size from the
catalogue bootloader entry, enforces offline / UEFI / EAC / proprietary
consent gates, and emits the deterministic plan (schemaVersion 2)
consumed by the renderer, the summary, and verify-install.
"""

from __future__ import annotations

PLAN_SCHEMA_VERSION = 2

EAC_ISOLATED_ESP_PATH = "/boot/EFI/hornero-eac/systemd-bootx64.efi"
EAC_LOADER_ENTRY_PATH = "/boot/loader/entries/hornero-competitive-gaming-eac.conf"
EAC_UEFI_LABEL = "HorneroOS Competitive Gaming (EAC Linux v2)"
EAC_BOOT_PACKAGES = ("cachyos-eac-signing-key", "systemd-boot-cachyos-signed")

GAMING_LAUNCHERS = {
    "steam": {
        "title": "Steam",
        "proprietary": True,
        "packages": ["steam"],
        "deferredBackend": None,
    },
    "lutris": {
        "title": "Lutris",
        "proprietary": False,
        "packages": ["lutris"],
        "deferredBackend": None,
    },
    "heroic-games-launcher": {
        "title": "Heroic Games Launcher",
        "proprietary": False,
        "packages": [],
        "deferredBackend": "flatpak",
    },
    "epic-games-launcher": {
        "title": "Epic Games Launcher",
        "proprietary": True,
        "packages": [],
        "deferredBackend": "guided",
    },
}


def esp_recommended_mib(
    bootloader_entry: dict,
    kernel_count: int,
    *,
    eac_ready: bool = False,
) -> int:
    """ESP size: catalogue base plus per-extra-kernel allowance (min 1024 MiB for EAC)."""
    if kernel_count < 1:
        raise ValueError("Select at least one kernel.")
    base = int(bootloader_entry["espBaseMiB"])
    per_kernel = int(bootloader_entry.get("perKernelMiB", 0))
    esp = base + per_kernel * (kernel_count - 1)
    if eac_ready and esp < 1024:
        esp = 1024
    return esp


def entry_packages(catalogue: dict, entry: dict) -> list[str]:
    """Packages for a kernel/bootloader/capability catalogue entry.

    The canonical catalogue declares direct ``packages:`` lists on these
    entries. A legacy ``packageSet:`` reference is also honoured so both
    shapes resolve to the same list — one schema, never silently empty.
    """
    packages = list(entry.get("packages", []))
    if entry.get("packageSet"):
        for package in _package_set_packages(catalogue, entry["packageSet"]):
            if package not in packages:
                packages.append(package)
    return packages


def _package_set_packages(catalogue: dict, set_id: str) -> list[str]:
    sets = catalogue.get("packageSets", {})
    # Bootloader/capability entries name a set as "bootloader:grub" or
    # "capability:bluetooth"; the catalogue key may carry that prefix.
    entry = sets.get(set_id)
    if entry is None and ":" in set_id:
        entry = sets.get(set_id.split(":", 1)[1])
    if entry is None:
        raise ValueError(f"unknown package set: {set_id}")
    return list(entry.get("packages", []))


def _launcher_consented(selection: dict, launcher_id: str) -> bool:
    if selection.get("proprietaryConsent") is True:
        return True
    consents = selection.get("launcherConsents")
    if isinstance(consents, dict) and consents.get(launcher_id) is True:
        return True
    return False


def validate_selection(catalogue: dict, selection: dict) -> list[str]:
    """Return actionable incompatibility messages (empty = valid)."""
    errors: list[str] = []
    providers_map = catalogue.get("kernelProviders") or {}
    kernels_map = catalogue.get("kernels") or {}
    perf_map = catalogue.get("performanceProfiles") or {}
    bootloaders_map = catalogue.get("bootloaders") or {}
    capabilities_map = catalogue.get("capabilities") or {}

    kernels = list(selection.get("kernels") or [])
    if not kernels:
        errors.append("Select at least one kernel.")
    if len(kernels) != len(set(kernels)):
        errors.append("Kernels must be unique.")
    for kernel in kernels:
        if kernel not in kernels_map:
            errors.append(
                f"Unknown kernel: {kernel}. Valid kernels: {sorted(kernels_map)}"
            )

    kernel_provider = selection.get("kernelProvider")
    if kernel_provider is not None:
        if providers_map and kernel_provider not in providers_map:
            errors.append(
                f"Unknown kernel provider: {kernel_provider}. "
                f"Valid providers: {sorted(providers_map)}"
            )
        elif kernel_provider == "arch-official":
            non_arch = [
                k for k in kernels
                if k in kernels_map and kernels_map[k].get("provider", "arch-official") != "arch-official"
            ]
            if non_arch:
                errors.append(
                    f"Kernel provider 'arch-official' cannot install non-Arch kernels: "
                    f"{', '.join(non_arch)}. Switch kernel provider to 'cachyos' or choose an Arch kernel."
                )

    primary = selection.get("primaryKernel")
    if kernels and primary not in kernels:
        errors.append("The primary kernel must be one of the installed kernels.")
    fallback = selection.get("fallbackKernel")
    if fallback is not None:
        if fallback not in kernels:
            errors.append("The fallback kernel must be one of the installed kernels.")
        if fallback == primary:
            errors.append("The fallback kernel must differ from the primary kernel.")

    offline = bool(selection.get("offline", False))
    if offline:
        if kernels != ["linux"] or primary != "linux" or fallback is not None:
            errors.append(
                "Offline installation only carries the default 'linux' kernel; "
                "reconnect to use additional or CachyOS kernels."
            )

    bootloader = selection.get("bootloader")
    firmware = selection.get("firmware")
    if bootloader not in bootloaders_map:
        errors.append(
            f"Unknown bootloader: {bootloader}. "
            f"Valid bootloaders: {sorted(bootloaders_map)}"
        )
    elif firmware and firmware not in bootloaders_map[bootloader].get("firmwares", []):
        if bootloader == "systemd-boot" and firmware == "bios":
            errors.append(
                "systemd-boot needs UEFI — this machine booted in legacy "
                "BIOS mode. Choose GRUB or reboot the installer in UEFI mode."
            )
        else:
            errors.append(
                f"{bootloader} does not support firmware: {firmware}."
            )

    perf_profile = selection.get("performanceProfile")
    if perf_profile is not None:
        if perf_map and perf_profile not in perf_map:
            errors.append(
                f"Unknown performance profile: {perf_profile}. "
                f"Valid profiles: {sorted(perf_map)}"
            )

    eac_mode = selection.get("eacMode", "standard")
    if eac_mode not in ("standard", "eac-ready"):
        errors.append(
            f"Unknown Secure Boot / EAC mode: {eac_mode}. Valid modes: ['standard', 'eac-ready']"
        )
    elif eac_mode == "eac-ready":
        if firmware != "uefi":
            errors.append(
                "Competitive Gaming / EAC Linux v2 mode requires UEFI firmware; "
                "legacy BIOS mode is unsupported."
            )
        if offline:
            errors.append(
                "Offline installation cannot enable Competitive Gaming / EAC Linux v2 mode; "
                "reconnect to fetch upstream-signed CachyOS EAC packages."
            )
        if "linux-cachyos-eac" not in kernels_map:
            errors.append(
                "Competitive Gaming / EAC Linux v2 mode requires linux-cachyos-eac in the catalogue."
            )
        elif "linux-cachyos-eac" not in kernels:
            errors.append(
                "Competitive Gaming / EAC Linux v2 mode requires linux-cachyos-eac "
                "as primary or fallback kernel."
            )

    launchers = selection.get("gamingLaunchers") or []
    if not isinstance(launchers, list):
        errors.append("gamingLaunchers must be a list of launcher IDs.")
    else:
        for launcher_id in launchers:
            if launcher_id not in GAMING_LAUNCHERS:
                errors.append(
                    f"Unknown gaming launcher: {launcher_id}. "
                    f"Valid launchers: {sorted(GAMING_LAUNCHERS)}"
                )
                continue
            spec = GAMING_LAUNCHERS[launcher_id]
            if spec["proprietary"] and not _launcher_consented(selection, launcher_id):
                errors.append(
                    f"Proprietary launcher '{spec['title']}' requires explicit proprietary consent."
                )
            if offline and spec["packages"]:
                errors.append(
                    f"Offline installation cannot install online launcher '{spec['title']}'; "
                    "deselect it or connect to the internet."
                )

    edition = selection.get("edition")
    editions = catalogue.get("editions") or {}
    role = (editions.get(edition) or {}).get("role", edition)
    for capability in selection.get("capabilities") or []:
        if capability not in capabilities_map:
            errors.append(
                f"Unknown capability: {capability}. "
                f"Valid capabilities: {sorted(capabilities_map)}"
            )
            continue
        applies_to = capabilities_map[capability].get("appliesTo")
        if applies_to and role not in applies_to and edition not in applies_to:
            title = capability[:1].upper() + capability[1:]
            edition_title = (editions.get(edition) or {}).get("title", edition)
            errors.append(
                f"{title} is not available for {edition_title} — "
                f"deselect it or choose a different edition."
            )
    return errors


def nvidia_module_for(kernels: list[str], warnings: list[str]) -> str | None:
    """Per-kernel NVIDIA module rule (mirrors hornero gaming module)."""
    if len(kernels) == 1 and kernels[0] == "linux":
        return "nvidia-open"
    if len(kernels) == 1 and kernels[0] == "linux-lts":
        return "nvidia-open-lts"
    if "linux-hardened" in kernels or "linux-cachyos-hardened" in kernels:
        warnings.append(
            "Hardened kernel with proprietary NVIDIA driver is unsupported upstream; "
            "prefer linux, linux-lts, or linux-cachyos."
        )
    if "linux-cachyos-eac" in kernels:
        warnings.append(
            "linux-cachyos-eac requires matching upstream-signed NVIDIA modules "
            "(linux-cachyos-eac-nvidia-open) aligned with nvidia-utils; do not re-sign with sbctl."
        )
    warnings.append(
        "Multiple or non-standard kernels: using nvidia-open-dkms so one "
        "module builds for every installed kernel."
    )
    return "nvidia-open-dkms"


def build_plan(catalogue: dict, selection: dict) -> dict:
    """Build the deterministic plan; raise ValueError on any conflict."""
    errors = validate_selection(catalogue, selection)
    if errors:
        raise ValueError("; ".join(errors))
    kernels_map = catalogue["kernels"]
    bootloaders_map = catalogue["bootloaders"]
    capabilities_map = catalogue.get("capabilities") or {}
    perf_map = catalogue.get("performanceProfiles") or {}

    kernels = list(selection["kernels"])
    primary = selection["primaryKernel"]
    # Primary first, remaining kernels keep selection order.
    ordered_kernels = [primary] + [k for k in kernels if k != primary]

    packages: list[str] = []
    warnings: list[str] = []

    def add(package: str) -> None:
        if package not in packages:
            packages.append(package)

    for kernel in ordered_kernels:
        for package in kernels_map[kernel].get("packages", []):
            add(package)
        headers = kernels_map[kernel].get("headers")
        if headers:
            add(headers)

    bootloader = selection["bootloader"]
    bootloader_entry = bootloaders_map[bootloader]
    for package in entry_packages(catalogue, bootloader_entry):
        add(package)

    services: list[str] = []
    for capability in selection.get("capabilities") or []:
        entry = capabilities_map[capability]
        for package in entry_packages(catalogue, entry):
            add(package)
        for service in entry.get("services", []):
            if service not in services:
                services.append(service)

    eac_mode = selection.get("eacMode", "standard")
    eac_ready = eac_mode == "eac-ready"
    if eac_ready:
        for pkg in EAC_BOOT_PACKAGES:
            add(pkg)

    launchers = list(dict.fromkeys(selection.get("gamingLaunchers") or []))
    deferred_apps: list[dict[str, str]] = []
    for launcher_id in launchers:
        spec = GAMING_LAUNCHERS[launcher_id]
        for pkg in spec["packages"]:
            add(pkg)
        if spec["deferredBackend"]:
            deferred_apps.append({"id": launcher_id, "backend": spec["deferredBackend"]})

    if selection.get("nvidiaModule"):
        module = nvidia_module_for(ordered_kernels, warnings)
        if module:
            add(module)

    required_providers = list(
        dict.fromkeys(
            kernels_map[k].get("provider", "arch-official") for k in ordered_kernels
        )
    )
    if eac_ready and "cachyos" not in required_providers:
        required_providers.append("cachyos")

    repository_levels: list[int] = []
    if "cachyos" in required_providers:
        repository_levels.append(1)

    perf_profile_id = selection.get("performanceProfile")
    if perf_profile_id is None and perf_map:
        perf_profile_id = next(
            (pid for pid, p in perf_map.items() if p.get("default") is True),
            "balanced",
        )
    perf_entry = perf_map.get(perf_profile_id) if perf_profile_id else None
    if perf_entry and perf_entry.get("scxScheduler") and 2 not in repository_levels:
        if "cachyos" in required_providers:
            repository_levels.append(2)
    if perf_profile_id == "competitive-gaming" and not eac_ready:
        warnings.append(
            "Performance profile 'competitive-gaming' works best with Secure Boot / EAC Linux v2 mode and linux-cachyos-eac."
        )

    provider_selection = selection.get("kernelProvider") or (
        "cachyos" if "cachyos" in required_providers else "arch-official"
    )

    plan = {
        "schemaVersion": PLAN_SCHEMA_VERSION,
        "selection": {
            "edition": selection.get("edition"),
            "compositor": selection.get("compositor"),
            "specializations": list(selection.get("specializations") or []),
            "capabilities": list(selection.get("capabilities") or []),
            "kernelProvider": provider_selection,
            "kernels": ordered_kernels,
            "primaryKernel": primary,
            "fallbackKernel": selection.get("fallbackKernel"),
            "performanceProfile": perf_profile_id,
            "bootloader": bootloader,
            "eacMode": eac_mode,
            "firmware": selection.get("firmware"),
            "encryption": selection.get("encryption", "none"),
            "offline": bool(selection.get("offline", False)),
            "gamingLaunchers": launchers,
            "proprietaryConsent": bool(selection.get("proprietaryConsent", False)),
        },
        "packages": packages,
        "services": services,
        "requiredProviders": required_providers,
        "repositoryLevels": sorted(repository_levels),
        "espRecommendedMiB": esp_recommended_mib(
            bootloader_entry, len(ordered_kernels), eac_ready=eac_ready
        ),
        "planWarnings": warnings,
    }
    if perf_entry is not None:
        plan["performanceConfig"] = {
            "profile": perf_profile_id,
            "scxScheduler": perf_entry.get("scxScheduler"),
            "powerProfile": perf_entry.get("powerProfile", "balanced"),
            "systemdSlice": perf_entry.get("systemdSlice", "user.slice"),
            "requiresRebootForEac": bool(perf_entry.get("requiresRebootForEac", False)),
            "fallbackScheduler": perf_entry.get("fallbackScheduler", "eevdf"),
        }
    if eac_ready:
        plan["eacBoot"] = {
            "enabled": True,
            "isolatedEspPath": EAC_ISOLATED_ESP_PATH,
            "loaderEntryPath": EAC_LOADER_ENTRY_PATH,
            "uefiLabel": EAC_UEFI_LABEL,
            "chainloadGrub": False,
            "sbctlAutosignForbidden": True,
            "preservesBootx64": True,
            "packages": list(EAC_BOOT_PACKAGES),
        }
    if deferred_apps:
        plan["deferredApps"] = deferred_apps
    return plan


def summary_text(plan: dict) -> str:
    """Human-readable deterministic summary of a plan."""
    sel = plan["selection"]
    lines = [
        f"Edition: {sel.get('edition')}",
        f"Kernel provider: {sel.get('kernelProvider', 'arch-official')}",
        f"Kernels: {', '.join(sel['kernels'])} (primary: {sel['primaryKernel']}"
        + (f", fallback: {sel['fallbackKernel']}" if sel.get("fallbackKernel") else "")
        + ")",
        f"Performance profile: {sel.get('performanceProfile') or 'balanced'}",
        f"Bootloader: {sel['bootloader']} ({sel.get('firmware')})",
        f"EAC Secure Boot mode: {sel.get('eacMode', 'standard')}",
        f"ESP recommended: {plan['espRecommendedMiB']} MiB",
        f"Capabilities: {', '.join(sel['capabilities']) or 'none'}",
        f"Specializations: {', '.join(sel['specializations']) or 'none'}",
        f"Gaming launchers: {', '.join(sel.get('gamingLaunchers') or []) or 'none'}",
        f"Encryption: {sel.get('encryption', 'none')}",
    ]
    for warning in plan.get("planWarnings", []):
        lines.append(f"Warning: {warning}")
    return "\n".join(lines)
