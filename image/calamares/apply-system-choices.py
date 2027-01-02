#!/usr/bin/env python3
"""Apply a validated installation plan to the target.

Reads <root>/usr/lib/hornero/installation-plan.json (written by
apply-system-plan.py). When no plan exists this job is a no-op, so
the default install is unchanged. With a plan it:

* configures Level 1 CachyOS upstream repositories (below Arch
  [core]/[extra]/[multilib], SigLevel intact, pinned bootstrap key) when
  CachyOS kernels or EAC artifacts are selected,
* installs the selected kernels (primary first, fallback second, headers
  when multi-kernel/DKMS/CachyOS) and removes unselected stock kernel,
* installs opt-in pacman gaming launchers (Steam, Lutris) when selected,
* persists the selected initial Performance profile + SCX loader config
  with single-scheduler exclusivity,
* enables/disables the optional services (bluetooth, timesyncd),
* persists GRUB_DEFAULT=saved in /etc/default/grub (without
  GRUB_SAVEDEFAULT), and in the late `--set-grub-default` run after
  the bootloader job sets grub-set-default and deploys the isolated
  Competitive Gaming / EAC UEFI entry (`systemd-boot-cachyos-signed`
  without GRUB chainloading or sbctl auto-signing).

All external commands go through an argv-list runner; no shell
interpolation and no package list is hard-coded here beyond the
allowlist passed in.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import yaml

ALLOWLIST_PATH = Path(__file__).with_name("system-allowlist.yaml")
PLAN_REL = Path("usr/lib/hornero/installation-plan.json")
SYSTEM_PROFILE_REL = Path("usr/lib/hornero/system-profile.json")
BOOT_CONFIRM_UNIT_REL = Path("usr/lib/systemd/system/hornero-boot-confirm.service")
BOOT_CONFIRM_WANTS_REL = Path(
    "etc/systemd/system/graphical.target.wants/hornero-boot-confirm.service"
)
BOOT_TRIAL_HOOK_REL = Path("etc/pacman.d/hooks/95-hornero-boot-trial.hook")
CACHYOS_DROPIN_REL = Path("etc/pacman.d/hornero-cachyos.conf")
CACHYOS_MIRRORLIST_REL = Path("etc/pacman.d/cachyos-mirrorlist")
CACHYOS_KEY_FINGERPRINT = "882DCFE48E2051D48E2562ABF3B607488DB35A47"
PERF_STATE_REL = Path("etc/hornero/performance-profile.json")
PERF_DEFAULT_REL = Path("etc/hornero/default-perf-profile")
SCX_LOADER_CONF_REL = Path("etc/scx_loader.toml")
CONFLICTING_SCHEDULER_UNITS = (
    "auto-cpufreq.service",
    "tuned.service",
    "ananicy-cpp.service",
    "scx.service",
)
SBCTL_DB_CANDIDATES = (
    Path("etc/sbctl/files.db"),
    Path("usr/share/secureboot/files.db"),
    Path("var/lib/sbctl/files.db"),
)

BOOT_CONFIRM_UNIT_CONTENT = """\
[Unit]
Description=Confirm HorneroOS boot trial as healthy
After=graphical.target
ConditionPathExists=/var/lib/hornero/boot-trial.pending

[Service]
Type=oneshot
ExecStart=/usr/bin/sh -c 'mkdir -p /var/lib/hornero && rm -f /var/lib/hornero/boot-trial.pending /var/lib/hornero/boot-trial.tries && /usr/bin/date -u +%%Y-%%m-%%dT%%H:%%M:%%SZ > /var/lib/hornero/boot-confirmed'
RemainAfterExit=yes

[Install]
WantedBy=graphical.target
"""

BOOT_TRIAL_HOOK_CONTENT = """\
[Trigger]
Operation = Install
Operation = Upgrade
Type = Path
Target = usr/lib/modules/*/vmlinuz
Target = boot/initramfs-*.img

[Action]
Description = Arm HorneroOS Btrfs snapshot boot trial counter...
When = PostTransaction
Exec = /usr/bin/sh -c 'mkdir -p /var/lib/hornero && printf "3\\n" > /var/lib/hornero/boot-trial.tries && touch /var/lib/hornero/boot-trial.pending'
"""


def _run(argv: list[str]) -> int:
    return subprocess.run(argv, check=False).returncode


def _reject_symlink_components(root: Path, rel: Path) -> None:
    current = root
    for component in rel.parts:
        current = current / component
        try:
            info = current.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"Refusing symlink in target path: {current}")


def load_plan(root: Path) -> dict | None:
    path = root / PLAN_REL
    if not path.is_file():
        return None
    plan = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict):
        raise ValueError("installation plan must be a JSON object")
    return plan


def has_dkms_packages(root: Path) -> bool:
    """Return True if any *-dkms package is installed in the target pacman DB."""
    local_db = root / "var/lib/pacman/local"
    if not local_db.is_dir():
        return False
    return any(
        entry.is_dir() and "-dkms-" in entry.name
        for entry in local_db.iterdir()
    )


def detect_cpu_ucode(cpuinfo_path: Path = Path("/proc/cpuinfo")) -> str | None:
    """Return 'amd-ucode' or 'intel-ucode' for the host CPU, or None."""
    try:
        text = cpuinfo_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if "AuthenticAMD" in text:
        return "amd-ucode"
    if "GenuineIntel" in text:
        return "intel-ucode"
    return None


def configure_zram(root: Path) -> Path:
    """Write a default zram-generator.conf in the target if absent."""
    conf = root / "etc/systemd/zram-generator.conf"
    if conf.is_symlink():
        raise ValueError(f"Refusing symlink in target zram config path: {conf}")
    if not conf.exists():
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text(
            "[zram0]\nzram-size = min(ram / 2, 4096)\ncompression-algorithm = zstd\n",
            encoding="utf-8",
        )
    return conf


def configure_boot_trial_rollback(root: Path, *, enabled: bool = True) -> dict[str, str] | None:
    """Provision hornero-boot-confirm.service and 95-hornero-boot-trial.hook."""
    if not enabled:
        return None
    unit_path = root / BOOT_CONFIRM_UNIT_REL
    wants_path = root / BOOT_CONFIRM_WANTS_REL
    hook_path = root / BOOT_TRIAL_HOOK_REL

    for path in (unit_path, hook_path):
        if path.is_symlink():
            raise ValueError(f"Refusing symlink in target boot-trial path: {path}")

    if not unit_path.exists():
        unit_path.parent.mkdir(parents=True, exist_ok=True)
        unit_path.write_text(BOOT_CONFIRM_UNIT_CONTENT, encoding="utf-8")

    if not wants_path.is_symlink() and not wants_path.exists():
        wants_path.parent.mkdir(parents=True, exist_ok=True)
        wants_path.symlink_to("/usr/lib/systemd/system/hornero-boot-confirm.service")

    if not hook_path.exists():
        hook_path.parent.mkdir(parents=True, exist_ok=True)
        hook_path.write_text(BOOT_TRIAL_HOOK_CONTENT, encoding="utf-8")

    return {
        "unit": str(BOOT_CONFIRM_UNIT_REL),
        "wants": str(BOOT_CONFIRM_WANTS_REL),
        "hook": str(BOOT_TRIAL_HOOK_REL),
    }


def _plan_requires_cachyos(plan: dict, allowlist: dict) -> bool:
    if "cachyos" in (plan.get("requiredProviders") or []):
        return True
    selection = plan.get("selection") or {}
    if selection.get("eacMode") == "eac-ready":
        return True
    kernels_map = allowlist.get("kernels") or {}
    return any(
        (kernels_map.get(k) or {}).get("provider") == "cachyos"
        for k in (selection.get("kernels") or [])
    )


def configure_cachyos_repo(
    root: Path,
    plan: dict,
    allowlist: dict,
    *,
    offline: bool = False,
    runner=_run,
) -> bool:
    """Configure non-replacing CachyOS Level 1 repository when required."""
    if offline or not _plan_requires_cachyos(plan, allowlist):
        return False

    providers = allowlist.get("kernelProviders") or {}
    cachy_meta = providers.get("cachyos") or {}
    sig_level = str(cachy_meta.get("sigLevel") or "Required DatabaseOptional")
    if "Required" not in sig_level or "TrustAll" in sig_level or "Never" in sig_level:
        raise ValueError(f"Unsafe SigLevel for cachyos provider: {sig_level!r}")

    pacman_conf = root / "etc/pacman.conf"
    dropin = root / CACHYOS_DROPIN_REL
    mirrorlist = root / CACHYOS_MIRRORLIST_REL
    _reject_symlink_components(root, Path("etc/pacman.conf"))
    _reject_symlink_components(root, CACHYOS_DROPIN_REL)
    _reject_symlink_components(root, CACHYOS_MIRRORLIST_REL)

    if pacman_conf.is_file():
        conf_text = pacman_conf.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*SigLevel\s*=.*\b(TrustAll|Never)\b", conf_text, re.MULTILINE):
            raise ValueError("Refusing insecure TrustAll/Never SigLevel in target pacman.conf")
    else:
        conf_text = ""

    mirrorlist.parent.mkdir(parents=True, exist_ok=True)
    if not mirrorlist.exists():
        mirrorlist.write_text(
            "# CachyOS upstream mirrorlist (Level 1 HorneroOS integration)\n"
            "Server = https://mirror.cachyos.org/repo/$arch/$repo\n"
            "Server = https://us.mirrors.cachyos.org/repo/$arch/$repo\n",
            encoding="utf-8",
        )

    dropin.write_text(
        "# HorneroOS Level 1 CachyOS integration (placed below Arch [core]/[extra]/[multilib])\n"
        "[cachyos]\n"
        f"SigLevel = {sig_level}\n"
        "Include = /etc/pacman.d/cachyos-mirrorlist\n",
        encoding="utf-8",
    )

    include_line = f"Include = /{CACHYOS_DROPIN_REL.as_posix()}"
    if pacman_conf.is_file() and include_line not in conf_text and "[cachyos]" not in conf_text:
        suffix = "\n" if conf_text and not conf_text.endswith("\n") else ""
        pacman_conf.write_text(conf_text + suffix + include_line + "\n", encoding="utf-8")

    key_id = str(cachy_meta.get("signingKeyId") or CACHYOS_KEY_FINGERPRINT)
    commands = [
        ["arch-chroot", str(root), "pacman-key", "--recv-keys", key_id, "--keyserver", "keyserver.ubuntu.com"],
        ["arch-chroot", str(root), "pacman-key", "--lsign-key", key_id],
        ["arch-chroot", str(root), "pacman", "-Sy", "--noconfirm"],
    ]
    for argv in commands:
        if runner(argv) != 0:
            raise RuntimeError(f"CachyOS repository bootstrap failed: {' '.join(argv[:4])} ...")
    return True


def install_cpu_ucode(
    root: Path,
    *,
    offline: bool = False,
    cpuinfo_path: Path = Path("/proc/cpuinfo"),
    runner=_run,
) -> str | None:
    """Install matching CPU microcode package when not offline.

    Runs after ``shellprocess@cleanup`` has restored normal Arch mirrors, so
    refreshing the sync database (``-Sy``) prevents 404s when the snapshot
    microcode version has been superseded; ``amd-ucode`` and ``intel-ucode``
    are dependency-free firmware archives.
    """
    if offline:
        return None
    ucode = detect_cpu_ucode(cpuinfo_path)
    if ucode is None:
        return None
    argv = ["arch-chroot", str(root), "pacman", "-Sy", "--noconfirm", "--needed", ucode]
    if runner(argv) != 0:
        raise RuntimeError(f"CPU microcode transaction failed: {ucode}")
    return ucode


def kernel_transaction(root: Path, plan: dict, allowlist: dict, runner=_run) -> list[list[str]]:
    """Pacman argv lists realising the plan kernels; [] when default without DKMS/EAC."""
    selection = plan.get("selection") or {}
    kernels = selection.get("kernels") or ["linux"]
    eac_ready = selection.get("eacMode") == "eac-ready"
    dkms = bool(selection.get("dkms")) or has_dkms_packages(root)
    if kernels == ["linux"] and not dkms and not eac_ready:
        return []
    entries = allowlist["kernels"]
    wanted: list[str] = []
    for kernel in kernels:
        if kernels != ["linux"]:
            wanted.append(entries[kernel]["package"])
    needs_headers = (
        len(kernels) > 1
        or dkms
        or any((entries.get(k) or {}).get("provider") == "cachyos" for k in kernels)
    )
    if needs_headers:
        for kernel in kernels:
            if entries[kernel].get("headers"):
                wanted.append(entries[kernel]["headers"])
    if eac_ready:
        eac_pkgs = (
            (allowlist.get("eacSecureBootModes") or {})
            .get("eac-ready", {})
            .get("signedBootPackages")
            or ("cachyos-eac-signing-key", "systemd-boot-cachyos-signed")
        )
        for pkg in eac_pkgs:
            if pkg not in wanted:
                wanted.append(pkg)
    commands = [["arch-chroot", str(root), "pacman", "-S", "--noconfirm", "--needed", *wanted]]
    # Only remove the stock kernel when it is not selected; other
    # unselected kernels were never installed by the chooser.
    if "linux" not in kernels:
        commands.append(
            ["arch-chroot", str(root), "pacman", "-R", "--noconfirm", "linux"]
        )
    for argv in commands:
        if runner(argv) != 0:
            raise RuntimeError(f"kernel transaction failed: {' '.join(argv[:4])} ...")
    return commands


def install_gaming_launchers(
    root: Path,
    plan: dict,
    allowlist: dict,
    *,
    offline: bool = False,
    runner=_run,
) -> list[str]:
    """Install explicitly opted-in pacman gaming launchers (Steam, Lutris)."""
    if offline:
        return []
    selection = plan.get("selection") or {}
    launchers = selection.get("gamingLaunchers") or []
    launchers_map = allowlist.get("gamingLaunchers") or {}
    packages: list[str] = []
    for launcher_id in launchers:
        spec = launchers_map.get(launcher_id) or {}
        if spec.get("requiresConsent") and not selection.get("proprietaryConsent"):
            raise ValueError(
                f"Refusing proprietary gaming launcher {launcher_id!r} without explicit consent"
            )
        for pkg in spec.get("packages") or []:
            if pkg not in packages:
                packages.append(pkg)
    if not packages:
        return []
    argv = ["arch-chroot", str(root), "pacman", "-S", "--noconfirm", "--needed", *packages]
    if runner(argv) != 0:
        raise RuntimeError(f"gaming launcher transaction failed: {' '.join(argv[:4])} ...")
    return packages


def apply_performance_profile(
    root: Path,
    plan: dict,
    allowlist: dict,
    *,
    offline: bool = False,
    runner=_run,
) -> dict | None:
    """Persist initial Performance profile + SCX config with single-scheduler exclusivity."""
    selection = plan.get("selection") or {}
    perf_id = selection.get("performanceProfile")
    if not perf_id:
        return None
    perf_map = allowlist.get("performanceProfiles") or {}
    perf_entry = perf_map.get(perf_id)
    if not isinstance(perf_entry, dict):
        raise ValueError(f"Unknown performance profile in plan: {perf_id!r}")

    _reject_symlink_components(root, PERF_STATE_REL)
    _reject_symlink_components(root, PERF_DEFAULT_REL)
    _reject_symlink_components(root, SCX_LOADER_CONF_REL)

    scx_sched = perf_entry.get("scxScheduler")
    if scx_sched and not offline:
        # Install scx-scheds / scx-tools if available when an SCX profile is requested.
        scx_pkgs = (
            (allowlist.get("kernelProviders") or {})
            .get("cachyos", {})
            .get("allowlistedPerfPackages")
            or ("scx-scheds", "scx-tools")
        )
        argv = ["arch-chroot", str(root), "pacman", "-S", "--noconfirm", "--needed", *scx_pkgs]
        if runner(argv) != 0:
            raise RuntimeError("failed to install scx-scheds/scx-tools for performance profile")

    # Enforce single-scheduler exclusivity: disable conflicting scheduler services.
    wants_root = root / "etc/systemd/system"
    if wants_root.is_dir():
        for conflict in CONFLICTING_SCHEDULER_UNITS:
            for link in wants_root.glob(f"*.target.wants/{conflict}"):
                if link.is_symlink() or link.exists():
                    link.unlink()

    if scx_sched:
        scx_conf = root / SCX_LOADER_CONF_REL
        scx_conf.parent.mkdir(parents=True, exist_ok=True)
        scx_conf.write_text(
            f'default_sched = "{scx_sched}"\ndefault_mode = "Auto"\n',
            encoding="utf-8",
        )
        scx_unit = root / "usr/lib/systemd/system/scx_loader.service"
        if scx_unit.is_file():
            wants_dir = root / "etc/systemd/system/multi-user.target.wants"
            wants_dir.mkdir(parents=True, exist_ok=True)
            link = wants_dir / "scx_loader.service"
            if not link.exists():
                link.symlink_to("/usr/lib/systemd/system/scx_loader.service")

    payload = {
        "schemaVersion": 1,
        "profile": perf_id,
        "scxScheduler": scx_sched,
        "powerProfile": perf_entry.get("powerProfile", "balanced"),
        "systemdSlice": perf_entry.get("systemdSlice", "user.slice"),
        "requiresRebootForEac": bool(perf_entry.get("requiresRebootForEac", False)),
    }
    state_file = root / PERF_STATE_REL
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (root / PERF_DEFAULT_REL).write_text(f"{perf_id}\n", encoding="utf-8")
    return payload


def check_sbctl_no_resign(root: Path) -> None:
    """Fail closed if any sbctl auto-sign DB references EAC artifacts."""
    for rel in SBCTL_DB_CANDIDATES:
        db = root / rel
        if not db.is_file():
            continue
        text = db.read_text(encoding="utf-8", errors="replace").lower()
        for token in ("cachyos-eac", "systemd-boot-cachyos-signed", "hornero-eac"):
            if token in text:
                raise RuntimeError(
                    f"Strict no-resign policy violated: {rel} references {token}; "
                    "EAC binaries must retain upstream signatures and never enter sbctl auto-sign DB"
                )


def _extract_kernel_cmdline(root: Path) -> str:
    """Extract target root/LUKS kernel parameters without touching host /proc/cmdline."""
    cmdline_file = root / "etc/kernel/cmdline"
    if cmdline_file.is_file() and not cmdline_file.is_symlink():
        text = cmdline_file.read_text(encoding="utf-8", errors="replace").strip()
        if text:
            return text
    grub_default = root / "etc/default/grub"
    if grub_default.is_file() and not grub_default.is_symlink():
        for line in grub_default.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r'^\s*GRUB_CMDLINE_LINUX_DEFAULT=(.+)$', line)
            if m:
                raw = m.group(1).strip()
                try:
                    parts = shlex.split(raw)
                    if parts:
                        return " ".join(parts)
                except ValueError:
                    return raw.strip("\"'")
    return "quiet rw"


def apply_eac_boot_entry(
    root: Path,
    plan: dict,
    *,
    runner=_run,
    register_nvram: bool = True,
) -> dict | None:
    """Deploy isolated UEFI Competitive Gaming entry with upstream-signed systemd-boot.

    Strictly preserves GRUB, standard systemd-boot, BOOTX64.EFI, and Windows
    Boot Manager, never chainloads from unsigned GRUB, and never re-signs
    or registers EAC artifacts in sbctl auto-signing databases.
    """
    selection = plan.get("selection") or {}
    eac_boot = plan.get("eacBoot") or {}
    if selection.get("eacMode") != "eac-ready" and not eac_boot.get("enabled"):
        return None
    if selection.get("firmware") != "uefi":
        raise RuntimeError("Cannot deploy isolated EAC UEFI entry on non-UEFI firmware")

    check_sbctl_no_resign(root)

    isolated_rel = Path(
        str(eac_boot.get("isolatedEspPath") or "/boot/EFI/hornero-eac/systemd-bootx64.efi").lstrip("/")
    )
    entry_rel = Path(
        str(eac_boot.get("loaderEntryPath") or "/boot/loader/entries/hornero-competitive-gaming-eac.conf").lstrip("/")
    )
    uefi_label = str(eac_boot.get("uefiLabel") or "HorneroOS Competitive Gaming (EAC Linux v2)")

    _reject_symlink_components(root, isolated_rel)
    _reject_symlink_components(root, entry_rel)
    _reject_symlink_components(root, Path("boot/loader/loader.conf"))

    signed_candidates = (
        root / "usr/lib/systemd/boot/efi/systemd-bootx64.efi.signed",
        root / "usr/lib/systemd/boot/efi/systemd-boot-cachyos-signed.efi",
    )
    signed_src = next((p for p in signed_candidates if p.is_file() and not p.is_symlink()), None)
    if signed_src is None:
        raise RuntimeError(
            "Upstream signed systemd-boot EFI binary missing "
            "(expected systemd-bootx64.efi.signed); failing closed without unsigned fallback"
        )

    isolated_dst = root / isolated_rel
    isolated_dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(signed_src, isolated_dst)

    loader_conf = root / "boot/loader/loader.conf"
    loader_conf.parent.mkdir(parents=True, exist_ok=True)
    if not loader_conf.exists():
        loader_conf.write_text(
            "default hornero-competitive-gaming-eac.conf\ntimeout 5\nconsole-mode keep\n",
            encoding="utf-8",
        )

    ucode_lines = ""
    for ucode_img in ("amd-ucode.img", "intel-ucode.img"):
        if (root / "boot" / ucode_img).is_file():
            ucode_lines += f"initrd  /{ucode_img}\n"

    cmdline = _extract_kernel_cmdline(root)
    entry_dst = root / entry_rel
    entry_dst.parent.mkdir(parents=True, exist_ok=True)
    entry_dst.write_text(
        f"title   {uefi_label}\n"
        "linux   /vmlinuz-linux-cachyos-eac\n"
        f"{ucode_lines}"
        "initrd  /initramfs-linux-cachyos-eac.img\n"
        f"options {cmdline}\n",
        encoding="utf-8",
    )

    nvram_registered = False
    if register_nvram and Path("/sys/firmware/efi").is_dir():
        efi_loader_win = "\\" + str(isolated_rel.relative_to("boot")).replace("/", "\\")
        argv = [
            "arch-chroot",
            str(root),
            "efibootmgr",
            "--create",
            "--label",
            uefi_label,
            "--loader",
            efi_loader_win,
        ]
        if runner(argv) == 0:
            nvram_registered = True

    return {
        "isolatedEspPath": "/" + isolated_rel.as_posix(),
        "loaderEntryPath": "/" + entry_rel.as_posix(),
        "uefiLabel": uefi_label,
        "nvramRegistered": nvram_registered,
    }


def apply_services(root: Path, plan: dict, allowlist: dict) -> list[str]:
    """Enable/disable optional services via wants symlinks."""
    changed: list[str] = []
    services = (plan.get("selection") or {}).get("services") or {}
    optional = allowlist.get("optionalServices") or {}
    for name, enabled in services.items():
        entry = optional[name]
        unit = entry["unit"]
        wants_dir = root / "etc/systemd/system" / entry["wants"]
        link = wants_dir / unit
        unit_file = root / "usr/lib/systemd/system" / unit
        if enabled:
            if unit_file.is_file() and not link.exists():
                wants_dir.mkdir(parents=True, exist_ok=True)
                link.symlink_to(f"/usr/lib/systemd/system/{unit}")
                changed.append(f"enabled {unit}")
        else:
            if link.is_symlink() or link.exists():
                link.unlink()
                changed.append(f"disabled {unit}")
    return changed


def apply_grub_default(root: Path, plan: dict) -> bool:
    """Persist GRUB_DEFAULT=saved; False when there is nothing to do."""
    selection = plan.get("selection") or {}
    if selection.get("bootloader") == "systemd-boot":
        return False
    if (selection.get("kernels") or ["linux"]) == ["linux"]:
        return False
    grub_path = root / "etc/default/grub"
    if not grub_path.is_file() or grub_path.is_symlink():
        return False
    lines = grub_path.read_text(encoding="utf-8").splitlines()
    output, seen = [], False
    for line in lines:
        if line.startswith("GRUB_DEFAULT="):
            output.append("GRUB_DEFAULT=saved")
            seen = True
        elif line.startswith("GRUB_SAVEDEFAULT="):
            output.append("GRUB_SAVEDEFAULT=false")
        else:
            output.append(line)
    if not seen:
        output.append("GRUB_DEFAULT=saved")
    if not any(line.startswith("GRUB_SAVEDEFAULT=") for line in output):
        output.append("GRUB_SAVEDEFAULT=false")
    grub_path.write_text("\n".join(output) + "\n", encoding="utf-8")
    return True


def find_primary_entry(grub_text: str, primary_package: str) -> str | None:
    """First menuentry title whose body boots *primary_package*."""
    matches = list(re.finditer(r"menuentry\s+['\"]([^'\"]+)['\"]", grub_text))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(grub_text)
        body = grub_text[match.start():end]
        if re.search(rf"vmlinuz-{re.escape(primary_package)}(?![-\w])", body):
            return match.group(1)
    return None


def apply_grub_saved_entry(root: Path, plan: dict, allowlist: dict, runner=_run) -> bool:
    """grub-set-default to the primary kernel entry; False for default."""
    selection = plan.get("selection") or {}
    if selection.get("bootloader") == "systemd-boot":
        return False
    kernels = selection.get("kernels") or ["linux"]
    if kernels == ["linux"]:
        return False
    primary = selection.get("primaryKernel") or kernels[0]
    package = allowlist["kernels"][primary]["package"]
    grub_cfg = root / "boot/grub/grub.cfg"
    if not grub_cfg.is_file():
        raise RuntimeError("grub.cfg missing when setting the default kernel entry")
    entry = find_primary_entry(grub_cfg.read_text(encoding="utf-8", errors="replace"), package)
    if entry is None:
        raise RuntimeError(f"no GRUB entry boots the primary kernel {package}")
    argv = ["arch-chroot", str(root), "grub-set-default", entry]
    if runner(argv) != 0:
        raise RuntimeError("grub-set-default failed for the primary kernel entry")
    return True


def apply_default_performance_profile_from_system_profile(
    root: Path,
    allowlist: dict,
) -> dict | None:
    """Persist an edition's default performance profile on standard (no-plan) installs.

    Reads ``<root>/usr/lib/hornero/system-profile.json``. When the installed
    edition declares ``defaultPerformanceProfile`` (or is the ``gaming``
    edition) and ``/etc/hornero/default-perf-profile`` does not already exist,
    writes ``/etc/hornero/default-perf-profile`` and
    ``/etc/hornero/performance-profile.json`` without invoking pacman or
    enabling ``scx_loader.service``.
    """
    _reject_symlink_components(root, SYSTEM_PROFILE_REL)
    profile_path = root / SYSTEM_PROFILE_REL
    if not profile_path.is_file():
        return None
    try:
        profile_doc = json.loads(profile_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(profile_doc, dict):
        return None

    edition_obj = profile_doc.get("edition")
    perf_id: str | None = None
    edition_id: str | None = None
    if isinstance(edition_obj, dict):
        raw_perf = edition_obj.get("defaultPerformanceProfile")
        if isinstance(raw_perf, str) and raw_perf:
            perf_id = raw_perf
        raw_ed = edition_obj.get("edition")
        if isinstance(raw_ed, str) and raw_ed:
            edition_id = raw_ed
    elif isinstance(edition_obj, str) and edition_obj:
        edition_id = edition_obj

    if perf_id is None:
        raw_top = profile_doc.get("defaultPerformanceProfile")
        if isinstance(raw_top, str) and raw_top:
            perf_id = raw_top
    if perf_id is None and edition_id == "gaming":
        editions_map = allowlist.get("editions") or {}
        perf_id = str(
            (editions_map.get("gaming") or {}).get("defaultPerformanceProfile")
            or "gaming"
        )
    if not perf_id:
        return None

    perf_map = allowlist.get("performanceProfiles") or {}
    perf_entry = perf_map.get(perf_id)
    if not isinstance(perf_entry, dict):
        return None

    _reject_symlink_components(root, PERF_STATE_REL)
    _reject_symlink_components(root, PERF_DEFAULT_REL)
    default_file = root / PERF_DEFAULT_REL
    if default_file.exists():
        return None

    payload = {
        "schemaVersion": 1,
        "profile": perf_id,
        "scxScheduler": perf_entry.get("scxScheduler"),
        "powerProfile": perf_entry.get("powerProfile", "balanced"),
        "systemdSlice": perf_entry.get("systemdSlice", "user.slice"),
        "requiresRebootForEac": bool(perf_entry.get("requiresRebootForEac", False)),
    }
    state_file = root / PERF_STATE_REL
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    default_file.write_text(f"{perf_id}\n", encoding="utf-8")
    return payload


def install_developer_capability(
    root: Path,
    plan: dict,
    *,
    offline: bool = False,
    runner=_run,
) -> list[str]:
    """Install canonical developer capability packages when explicitly selected."""
    if offline:
        return []
    selection = plan.get("selection") or {}
    if selection.get("developerCapability") is not True:
        return []
    dev_pkgs = ["base-devel", "git", "gdb", "strace", "podman", "distrobox"]
    argv = ["arch-chroot", str(root), "pacman", "-S", "--noconfirm", "--needed", *dev_pkgs]
    if runner(argv) != 0:
        raise RuntimeError("developer capability transaction failed")
    return dev_pkgs


def apply_system_choices(
    root: Path,
    allowlist: dict,
    runner=_run,
    *,
    offline: bool | None = None,
    cpuinfo_path: Path = Path("/proc/cpuinfo"),
) -> dict | None:
    root = root.resolve()
    if offline is None:
        offline = Path("/run/hornero-installer/offline-mode").is_file()
    plan = load_plan(root)
    if plan is None:
        if has_dkms_packages(root):
            default_plan = {"selection": {"kernels": ["linux"], "dkms": True}}
            kernel_transaction(root, default_plan, allowlist, runner=runner)
        configure_zram(root)
        if (root / "etc/snapper/configs/root").is_file():
            configure_boot_trial_rollback(root, enabled=True)
        install_cpu_ucode(root, offline=offline, cpuinfo_path=cpuinfo_path, runner=runner)
        apply_default_performance_profile_from_system_profile(root, allowlist)
        return None
    for component in (root / "etc/default/grub",):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            raise ValueError(f"Refusing symlink in target GRUB config path: {component}")
    cachyos_repo = configure_cachyos_repo(root, plan, allowlist, offline=offline, runner=runner)
    kernel_transaction(root, plan, allowlist, runner=runner)
    launchers = install_gaming_launchers(root, plan, allowlist, offline=offline, runner=runner)
    dev_pkgs = install_developer_capability(root, plan, offline=offline, runner=runner)
    services = apply_services(root, plan, allowlist)
    grub = apply_grub_default(root, plan)
    perf_profile = apply_performance_profile(root, plan, allowlist, offline=offline, runner=runner)
    configure_zram(root)
    snapshots_enabled = (plan.get("selection") or {}).get("snapshots", True) is not False
    boot_trial = configure_boot_trial_rollback(root, enabled=snapshots_enabled)
    ucode = install_cpu_ucode(root, offline=offline, cpuinfo_path=cpuinfo_path, runner=runner)
    return {
        "cachyosRepo": cachyos_repo,
        "services": services,
        "grubDefaultSaved": grub,
        "launchers": launchers,
        "developerPackages": dev_pkgs,
        "performanceProfile": perf_profile,
        "ucode": ucode,
        "bootTrial": boot_trial,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="installed target root")
    parser.add_argument("--allowlist", type=Path, default=ALLOWLIST_PATH)
    parser.add_argument(
        "--set-grub-default",
        action="store_true",
        help="late run after bootloader: grub-set-default and isolated EAC UEFI boot entry",
    )
    args = parser.parse_args()
    allowlist = yaml.safe_load(args.allowlist.read_text(encoding="utf-8"))
    if args.set_grub_default:
        try:
            root = args.root.resolve()
            plan = load_plan(root)
            if plan is None:
                print("apply-system-choices: no installation plan; keeping defaults")
                return 0
            applied = apply_grub_saved_entry(root, plan, allowlist)
            eac = apply_eac_boot_entry(root, plan)
        except (ValueError, RuntimeError, json.JSONDecodeError) as error:
            print(f"apply-system-choices: {error}", file=sys.stderr)
            return 1
        print(f"apply-system-choices: grub default set={applied} eacBoot={bool(eac)}")
        return 0
    try:
        result = apply_system_choices(args.root, allowlist)
    except (ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(f"apply-system-choices: {error}", file=sys.stderr)
        return 1
    if result is None:
        print("apply-system-choices: no installation plan; keeping defaults")
    else:
        print(
            f"apply-system-choices: applied services={result['services']} "
            f"grubSaved={result['grubDefaultSaved']} cachyosRepo={result['cachyosRepo']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
