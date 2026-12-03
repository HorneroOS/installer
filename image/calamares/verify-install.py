#!/usr/bin/env python3
"""Verify the installed target before Calamares may report success.

"All done" must mean the target can actually boot: a generated GRUB
configuration, a kernel image, and its initramfs must exist in the
target, a real user must have been created, the target must identify
itself, and no installer-only package repository may remain enabled.
This runs after the bootloader step and before umount; any problem
fails the installation instead of presenting a false success.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path


def _load_plan(root: Path, plan: dict | None) -> dict | None:
    if plan is not None:
        return plan
    plan_path = root / "usr/lib/hornero/installation-plan.json"
    if plan_path.is_file():
        return json.loads(plan_path.read_text(encoding="utf-8"))
    return None


def _service_enabled(root: Path, service: str) -> bool:
    """True when `systemctl enable <service>` left its wants symlink.

    The link lands in the `.target.wants` directory named by the
    unit's own [Install] WantedBy — bluetooth.service, for example,
    enables under `bluetooth.target.wants`, not
    `multi-user.target.wants`. Accept any target's wants dir.
    """
    wants_root = root / "etc/systemd/system"
    if not wants_root.is_dir():
        return False
    return any(wants_root.glob(f"*.target.wants/{service}"))


def _user_service_enabled(root: Path, service: str) -> bool:
    """True when a systemd user unit has a `.target.wants` enablement symlink."""
    for rel in ("etc/systemd/user", "usr/lib/systemd/user"):
        wants_root = root / rel
        if wants_root.is_dir() and any(wants_root.glob(f"*.target.wants/{service}")):
            return True
    return False


def _user_unit_path(root: Path, service: str) -> Path | None:
    for rel in (f"etc/systemd/user/{service}", f"usr/lib/systemd/user/{service}"):
        candidate = root / rel
        if candidate.is_file():
            return candidate
    return None


def verify_install(root: Path, plan: dict | None = None) -> list[str]:
    problems: list[str] = []
    plan = _load_plan(root, plan)

    def require_file(rel: str, what: str) -> None:
        path = root / rel
        if not path.is_file() or path.stat().st_size == 0:
            problems.append(f"missing or empty {what}: {rel}")

    if plan is None:
        # Legacy single-kernel GRUB flow (unchanged).
        require_file("boot/grub/grub.cfg", "GRUB configuration")
        require_file("boot/vmlinuz-linux", "kernel image")
        require_file("boot/initramfs-linux.img", "initramfs")
        # Bluetooth gate (legacy/no-plan only; the plan path below
        # generalizes this via plan["services"]): enabled, not
        # mandatory — pass when bluez absent, fail only if its unit
        # exists but the enablement symlink is missing.
        if (root / "usr/lib/systemd/system/bluetooth.service").is_file():
            if not _service_enabled(root, "bluetooth.service"):
                problems.append(
                    "bluetooth.service installed but not enabled: "
                    "etc/systemd/system/*.target.wants/bluetooth.service"
                )
    else:
        selection = plan.get("selection", {})
        kernels = selection.get("kernels") or ["linux"]
        for kernel in kernels:
            require_file(f"boot/vmlinuz-{kernel}", f"kernel image ({kernel})")
            require_file(f"boot/initramfs-{kernel}.img", f"initramfs ({kernel})")
            require_file(
                f"boot/initramfs-{kernel}-fallback.img",
                f"fallback initramfs ({kernel})",
            )
        # ESP capacity: the plan's espRecommendedMiB must fit the
        # filesystem that holds /boot (the ESP on UEFI installs). A
        # too-small ESP strands kernel updates; fail before success.
        esp_recommended = plan.get("espRecommendedMiB")
        if esp_recommended:
            boot_dir = root / "boot"
            if not boot_dir.is_dir():
                problems.append("missing boot directory: boot")
                boot_total_mib = 0
            else:
                boot_total_mib = shutil.disk_usage(boot_dir).total // (1024 * 1024)
            if boot_total_mib < int(esp_recommended):
                problems.append(
                    f"boot filesystem too small for the selected kernels: "
                    f"{boot_total_mib} MiB available, plan recommends "
                    f"{esp_recommended} MiB (espRecommendedMiB)"
                )
        bootloader = selection.get("bootloader", "grub")
        if bootloader == "systemd-boot":
            require_file("boot/loader/loader.conf", "systemd-boot loader configuration")
            entries = sorted((root / "boot/loader/entries").glob("*.conf")) if (root / "boot/loader/entries").is_dir() else []
            entry_text = "\n".join(
                entry.read_text(encoding="utf-8", errors="replace") for entry in entries
            )
            for kernel in kernels:
                if not re.search(rf"vmlinuz-{re.escape(kernel)}(?![-\w])", entry_text):
                    problems.append(
                        f"no systemd-boot entry for kernel {kernel}: boot/loader/entries/*.conf"
                    )
        else:
            require_file("boot/grub/grub.cfg", "GRUB configuration")
            grub_cfg = root / "boot/grub/grub.cfg"
            if grub_cfg.is_file():
                grub_text = grub_cfg.read_text(encoding="utf-8", errors="replace")
                for kernel in kernels:
                    if not re.search(rf"vmlinuz-{re.escape(kernel)}(?![-\w])", grub_text):
                        problems.append(
                            f"GRUB configuration has no entry for kernel {kernel}: boot/grub/grub.cfg"
                        )
                if len(kernels) > 1:
                    grubenv = root / "boot/grub/grubenv"
                    env_text = grubenv.read_text(encoding="utf-8", errors="replace") if grubenv.is_file() else ""
                    if "saved_entry=" not in env_text:
                        problems.append(
                            "multi-kernel install has no saved_entry in "
                            "boot/grub/grubenv; the primary kernel is not the default"
                        )
        eac_boot = plan.get("eacBoot") or {}
        if eac_boot.get("enabled") or selection.get("eacMode") == "eac-ready":
            isolated_rel = str(
                eac_boot.get("isolatedEspPath") or "/boot/EFI/hornero-eac/systemd-bootx64.efi"
            ).lstrip("/")
            entry_rel = str(
                eac_boot.get("loaderEntryPath") or "/boot/loader/entries/hornero-competitive-gaming-eac.conf"
            ).lstrip("/")
            require_file(isolated_rel, "isolated EAC signed systemd-boot EFI binary")
            require_file(entry_rel, "EAC Competitive Gaming loader entry")
            entry_file = root / entry_rel
            if entry_file.is_file():
                entry_content = entry_file.read_text(encoding="utf-8", errors="replace")
                if not re.search(r"vmlinuz-linux-cachyos-eac(?![-\w])", entry_content):
                    problems.append(
                        f"EAC loader entry does not boot vmlinuz-linux-cachyos-eac: {entry_rel}"
                    )
            for db_rel in ("etc/sbctl/files.db", "usr/share/secureboot/files.db", "var/lib/sbctl/files.db"):
                db_path = root / db_rel
                if db_path.is_file():
                    db_text = db_path.read_text(encoding="utf-8", errors="replace").lower()
                    for token in ("cachyos-eac", "systemd-boot-cachyos-signed", "hornero-eac"):
                        if token in db_text:
                            problems.append(
                                f"strict no-resign policy violated: {db_rel} registers {token}"
                            )
            grub_cfg = root / "boot/grub/grub.cfg"
            if grub_cfg.is_file():
                grub_text = grub_cfg.read_text(encoding="utf-8", errors="replace").lower()
                if "hornero-eac" in grub_text or "systemd-boot-cachyos-signed" in grub_text:
                    problems.append(
                        "GRUB must not chainload systemd-boot-cachyos-signed or hornero-eac: boot/grub/grub.cfg"
                    )
        perf_cfg = plan.get("performanceConfig") or {}
        if perf_cfg.get("profile"):
            perf_state = root / "etc/hornero/performance-profile.json"
            if not perf_state.is_file():
                problems.append(
                    "missing recorded initial performance profile: etc/hornero/performance-profile.json"
                )
            else:
                try:
                    perf_doc = json.loads(perf_state.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    problems.append(
                        "invalid JSON in etc/hornero/performance-profile.json"
                    )
                else:
                    if perf_doc.get("profile") != perf_cfg.get("profile"):
                        problems.append(
                            f"performance-profile.json mismatch: expected {perf_cfg.get('profile')!r}, "
                            f"got {perf_doc.get('profile')!r}"
                        )
            if perf_cfg.get("scxScheduler"):
                for conflict in ("auto-cpufreq.service", "tuned.service", "ananicy-cpp.service"):
                    if _service_enabled(root, conflict):
                        problems.append(
                            f"single-scheduler exclusivity violated: {conflict} enabled alongside SCX"
                        )
        if selection.get("swap") == "partition":
            fstab = root / "etc/fstab"
            fstab_text = fstab.read_text(encoding="utf-8", errors="replace") if fstab.is_file() else ""
            if " swap " not in fstab_text and "\tswap\t" not in fstab_text:
                problems.append(
                    "swap partition was selected but etc/fstab has no swap entry"
                )
        # Capability services (generalizes the legacy Bluetooth gate):
        # when the plan's service unit was installed, its enablement
        # symlink must exist. Absent unit = capability not installed.
        for service in plan.get("services", []):
            if (root / f"usr/lib/systemd/system/{service}").is_file():
                if not _service_enabled(root, service):
                    problems.append(
                        f"{service} installed but not enabled: "
                        f"etc/systemd/system/*.target.wants/{service}"
                    )
            elif _user_unit_path(root, service) is not None:
                if not _user_service_enabled(root, service):
                    problems.append(
                        f"{service} user unit installed but not enabled: "
                        f"etc/systemd/user/*.target.wants/{service}"
                    )

    os_release = root / "etc/os-release"
    if not os_release.is_file() or "ID=" not in os_release.read_text(
        encoding="utf-8", errors="replace"
    ):
        problems.append("missing distribution identity: etc/os-release")

    passwd = root / "etc/passwd"
    has_user = False
    if passwd.is_file():
        for line in passwd.read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split(":")
            if len(parts) >= 3 and parts[2].isdigit() and int(parts[2]) >= 1000:
                has_user = True
                break
    if not has_user:
        problems.append("no regular user (uid >= 1000) in etc/passwd")

    pacman_conf = root / "etc/pacman.conf"
    if pacman_conf.is_file():
        pacman_text = pacman_conf.read_text(encoding="utf-8", errors="replace")
        if "hornero-installer" in pacman_text:
            problems.append("installer-only repository still enabled in etc/pacman.conf")
        if re.search(r"^\s*SigLevel\s*=.*\b(TrustAll|Never)\b", pacman_text, re.MULTILINE):
            problems.append("insecure SigLevel (TrustAll/Never) in etc/pacman.conf")
    cachyos_dropin = root / "etc/pacman.d/hornero-cachyos.conf"
    if cachyos_dropin.is_file():
        dropin_text = cachyos_dropin.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*SigLevel\s*=.*\b(TrustAll|Never)\b", dropin_text, re.MULTILINE):
            problems.append("insecure SigLevel (TrustAll/Never) in etc/pacman.d/hornero-cachyos.conf")

    zram_conf = root / "etc/systemd/zram-generator.conf"
    if zram_conf.is_file():
        zram_text = zram_conf.read_text(encoding="utf-8", errors="replace")
        if "[zram0]" not in zram_text:
            problems.append("invalid zram-generator configuration (missing [zram0]): etc/systemd/zram-generator.conf")

    mkinitcpio_conf = root / "etc/mkinitcpio.conf"
    if mkinitcpio_conf.is_file():
        mk_text = mkinitcpio_conf.read_text(encoding="utf-8", errors="replace")
        hooks_match = re.search(r"^\s*HOOKS=\(([^)]*)\)", mk_text, re.MULTILINE)
        if hooks_match:
            hooks = hooks_match.group(1).split()
            if "sd-encrypt" in hooks and "systemd" not in hooks:
                problems.append(
                    "mkinitcpio.conf uses sd-encrypt without systemd hook: etc/mkinitcpio.conf"
                )

    boot_confirm_unit = root / "usr/lib/systemd/system/hornero-boot-confirm.service"
    boot_trial_hook = root / "etc/pacman.d/hooks/95-hornero-boot-trial.hook"
    snapshots_required = bool(
        plan is not None and (plan.get("selection") or {}).get("snapshots") is True
    )
    if snapshots_required:
        require_file(
            "usr/lib/systemd/system/hornero-boot-confirm.service",
            "boot-confirm systemd service",
        )
        require_file(
            "etc/pacman.d/hooks/95-hornero-boot-trial.hook",
            "boot-trial pacman ALPM hook",
        )
    if snapshots_required and (root / "usr/bin/snapper").is_file():
        fstab = root / "etc/fstab"
        if fstab.is_file():
            fstab_text = fstab.read_text(encoding="utf-8", errors="replace")
            if "btrfs" in fstab_text and "/.snapshots" in fstab_text:
                require_file("etc/snapper/configs/root", "Snapper root configuration")
                require_file("etc/conf.d/snapper", "Snapper config registry")

    if boot_confirm_unit.is_file():
        unit_text = boot_confirm_unit.read_text(encoding="utf-8", errors="replace")
        if "[Unit]" not in unit_text or "[Service]" not in unit_text or "graphical.target" not in unit_text:
            problems.append(
                "invalid hornero-boot-confirm.service unit: "
                "usr/lib/systemd/system/hornero-boot-confirm.service"
            )
        if not _service_enabled(root, "hornero-boot-confirm.service"):
            problems.append(
                "hornero-boot-confirm.service installed but not enabled: "
                "etc/systemd/system/*.target.wants/hornero-boot-confirm.service"
            )
    if boot_trial_hook.is_file():
        hook_text = boot_trial_hook.read_text(encoding="utf-8", errors="replace")
        if "[Trigger]" not in hook_text or "[Action]" not in hook_text:
            problems.append(
                "invalid boot-trial ALPM hook (missing [Trigger] or [Action]): "
                "etc/pacman.d/hooks/95-hornero-boot-trial.hook"
            )

    flathub_setup_unit = _user_unit_path(root, "hornero-flathub-setup.service")
    if flathub_setup_unit is not None:
        flathub_text = flathub_setup_unit.read_text(encoding="utf-8", errors="replace")
        if "[Unit]" not in flathub_text or "[Service]" not in flathub_text:
            problems.append(
                f"invalid hornero-flathub-setup.service unit: {flathub_setup_unit.relative_to(root)}"
            )
        if not _user_service_enabled(root, "hornero-flathub-setup.service"):
            problems.append(
                "hornero-flathub-setup.service installed but not enabled: "
                "etc/systemd/user/*.target.wants/hornero-flathub-setup.service"
            )

    active_bootloader = (
        "grub"
        if plan is None
        else str((plan.get("selection") or {}).get("bootloader", "grub"))
    )
    default_grub = root / "etc/default/grub"
    if active_bootloader == "grub" and default_grub.is_file() and not default_grub.is_symlink():
        grub_default_text = default_grub.read_text(encoding="utf-8", errors="replace")
        theme_match = re.search(
            r'^\s*GRUB_THEME=["\']?([^"\'#\s]+)',
            grub_default_text,
            re.MULTILINE,
        )
        if theme_match:
            theme_rel = theme_match.group(1).lstrip("/")
            require_file(theme_rel, "GRUB theme")

    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Installed target root")
    parser.add_argument("--plan", type=Path, help="installation plan JSON (default: <root>/usr/lib/hornero/installation-plan.json if present)")
    args = parser.parse_args()
    plan = None
    if args.plan:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
    problems = verify_install(Path(args.root), plan=plan)
    for problem in problems:
        print(f"verify-install: {problem}", file=sys.stderr)
    if problems:
        return 1
    print("verify-install: target has GRUB config, kernel, initramfs, user, identity; no installer repo left enabled")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
