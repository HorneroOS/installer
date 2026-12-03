#!/usr/bin/env python3
"""Probe PCI display devices and record GPU vendors for netinstall.

Writes /run/hornero-installer/gpu-probe.json (no secrets, so 0644 is
safe) with the vendors found among PCI display-class devices
(03xx). scripts/render-netinstall.py consumes that file at ISO build
or candidate-render time to pre-select the open-source AMD/Intel GPU
groups; NVIDIA is never pre-selected (explicit proprietary opt-in).

Fail-closed: no lspci, no display device, or an unparsable line means
an empty vendor list, never a guessed pre-selection.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_OUTPUT = Path("/run/hornero-installer/gpu-probe.json")
VENDOR_BY_ID = {"1002": "amd", "8086": "intel", "10de": "nvidia"}
VM_VENDOR_BY_ID = {
    "1af4": "qemu",
    "1b36": "qemu",
    "1234": "qemu",
    "15ad": "vmware",
    "80ee": "virtualbox",
    "1414": "hyperv",
}
VM_GUEST_PACKAGES = {
    "qemu": ["qemu-guest-agent"],
    "vmware": ["open-vm-tools"],
    "virtualbox": ["virtualbox-guest-utils"],
    "hyperv": ["hyperv"],
}
# lspci -nn line: "01:00.0 VGA compatible controller [0300]: Vendor [1002:67df] ..."
# Non-greedy before the first [vendor:device] pair ensures a trailing
# subsystem ID never shadows the primary PCI vendor ID.
_LINE = re.compile(r"\[03[0-9a-fA-F]{2}\]:[^\n]*?\[([0-9a-fA-F]{4}):[0-9a-fA-F]{4}\]")
_ANY_PCI_VENDOR = re.compile(r"\[([0-9a-fA-F]{4}):[0-9a-fA-F]{4}\]")


def parse_lspci(text: str) -> list[str]:
    vendors: list[str] = []
    for line in text.splitlines():
        match = _LINE.search(line)
        if not match:
            continue
        vendor = VENDOR_BY_ID.get(match.group(1).lower())
        if vendor and vendor not in vendors:
            vendors.append(vendor)
    return vendors


def parse_vm_hypervisors(text: str) -> list[str]:
    """Detect virtual machine hypervisors from lspci -nn output."""
    hypervisors: list[str] = []
    for line in text.splitlines():
        for match in _ANY_PCI_VENDOR.finditer(line):
            vm = VM_VENDOR_BY_ID.get(match.group(1).lower())
            if vm and vm not in hypervisors:
                hypervisors.append(vm)
    return hypervisors


def detect_cpu_vendor(cpuinfo_text: str) -> tuple[str | None, str | None]:
    """Return (cpu_vendor, microcode_package) from /proc/cpuinfo text."""
    if "AuthenticAMD" in cpuinfo_text:
        return ("amd", "amd-ucode")
    if "GenuineIntel" in cpuinfo_text:
        return ("intel", "intel-ucode")
    return (None, None)


def detect_cpu_isa(cpuinfo_text: str) -> str:
    """Detect x86-64 microarchitecture level from /proc/cpuinfo flags."""
    flags: set[str] = set()
    for line in cpuinfo_text.splitlines():
        if line.lower().startswith("flags"):
            _, _, rhs = line.partition(":")
            flags.update(rhs.split())
            break
    v3_flags = {"avx", "avx2", "bmi1", "bmi2", "f16c", "fma", "movbe", "xsave"}
    v4_flags = v3_flags | {"avx512f", "avx512bw", "avx512cd", "avx512dq", "avx512vl"}
    if flags and v4_flags <= flags:
        return "x86-64-v4"
    if flags and v3_flags <= flags:
        return "x86-64-v3"
    return "x86-64-baseline"


def detect_ram_mib(meminfo_path: Path = Path("/proc/meminfo")) -> int | None:
    """Read total RAM in MiB from /proc/meminfo."""
    try:
        for line in meminfo_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    return int(parts[1]) // 1024
    except OSError:
        pass
    return None


def detect_security_firmware(root: Path = Path("/")) -> dict:
    """Read-only probe of UEFI, Secure Boot, TPM 2.0, and Windows dual-boot presence."""
    efi_dir = root / "sys/firmware/efi"
    firmware = "uefi" if efi_dir.is_dir() else "bios"
    secure_boot = "unsupported" if firmware == "bios" else "unknown"
    efivars = efi_dir / "efivars"
    if firmware == "uefi" and efivars.is_dir():
        for entry in efivars.glob("SecureBoot-*"):
            try:
                raw = entry.read_bytes()
                if len(raw) >= 5:
                    secure_boot = "enabled" if raw[4] == 1 else "disabled"
                    break
            except OSError:
                pass
    tpm2 = (root / "dev/tpmrm0").exists() or (root / "dev/tpm0").exists()
    windows_dual_boot = (root / "boot/EFI/Microsoft/Boot/bootmgfw.efi").is_file()
    return {
        "firmware": firmware,
        "secureBoot": secure_boot,
        "tpm2": tpm2,
        "windowsDualBoot": windows_dual_boot,
    }


def recommend_system_profile(hardware: dict, edition: str = "desktop") -> dict:
    """Compute honest, hardware-aware kernel and performance recommendations."""
    firmware = hardware.get("firmware", "uefi")
    isa = hardware.get("cpuIsa", "x86-64-baseline")
    vendors = hardware.get("vendors") or []
    ram_mib = hardware.get("ramMiB") or 0
    on_battery = bool(hardware.get("onBattery", False))

    provider = "arch-official"
    primary_kernel = "linux"
    fallback_kernel = "linux-lts" if ram_mib >= 4096 else None
    perf_profile = "balanced"
    eac_mode = "standard"

    if edition == "studio":
        perf_profile = "studio"
        primary_kernel = "linux-zen" if isa == "x86-64-baseline" else "linux"
    elif edition == "gaming":
        perf_profile = "gaming"
        if firmware == "uefi" and isa in {"x86-64-v3", "x86-64-v4"}:
            provider = "cachyos"
            primary_kernel = "linux-cachyos"
        else:
            primary_kernel = "linux-zen"
    elif on_battery:
        perf_profile = "battery"

    notes: list[str] = []
    if "nvidia" in vendors:
        notes.append(
            "NVIDIA GPU detected: proprietary userspace requires explicit opt-in and nvidia-open/nvidia-open-dkms."
        )
    if firmware == "uefi" and hardware.get("tpm2"):
        notes.append(
            "UEFI + TPM 2.0 detected: compatible with LUKS2 recovery and isolated EAC UEFI boot."
        )
    return {
        "kernelProvider": provider,
        "primaryKernel": primary_kernel,
        "fallbackKernel": fallback_kernel,
        "performanceProfile": perf_profile,
        "eacMode": eac_mode,
        "bootloader": "grub",
        "notes": notes,
    }


def probe(lspci_text: str | None = None) -> dict:
    if lspci_text is None:
        try:
            lspci_text = subprocess.check_output(
                ["lspci", "-nn"], text=True, timeout=15
            )
        except (OSError, subprocess.SubprocessError):
            lspci_text = ""
    return {"schemaVersion": 1, "vendors": parse_lspci(lspci_text)}


def probe_hardware(
    lspci_text: str | None = None,
    cpuinfo_text: str | None = None,
    *,
    root: Path = Path("/"),
) -> dict:
    """Comprehensive hardware probe: GPU vendors, VM hypervisors, CPU ISA, firmware, TPM 2.0."""
    if lspci_text is None:
        try:
            lspci_text = subprocess.check_output(
                ["lspci", "-nn"], text=True, timeout=15
            )
        except (OSError, subprocess.SubprocessError):
            lspci_text = ""
    if cpuinfo_text is None:
        try:
            cpuinfo_text = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
        except OSError:
            cpuinfo_text = ""
    vendors = parse_lspci(lspci_text)
    hypervisors = parse_vm_hypervisors(lspci_text)
    guest_packages: list[str] = []
    for vm in hypervisors:
        for pkg in VM_GUEST_PACKAGES.get(vm, []):
            if pkg not in guest_packages:
                guest_packages.append(pkg)
    cpu_vendor, ucode_pkg = detect_cpu_vendor(cpuinfo_text)
    cpu_isa = detect_cpu_isa(cpuinfo_text)
    ram_mib = detect_ram_mib(root / "proc/meminfo")
    sec = detect_security_firmware(root)
    result = {
        "schemaVersion": 2,
        "vendors": vendors,
        "vmHypervisors": hypervisors,
        "guestPackages": guest_packages,
        "cpuVendor": cpu_vendor,
        "cpuIsa": cpu_isa,
        "microcodePackage": ucode_pkg,
        "ramMiB": ram_mib,
        "firmware": sec["firmware"],
        "secureBoot": sec["secureBoot"],
        "tpm2": sec["tpm2"],
        "windowsDualBoot": sec["windowsDualBoot"],
    }
    result["recommendation"] = recommend_system_profile(result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--lspci-output", type=Path, help="read recorded lspci -nn output instead of running lspci")
    args = parser.parse_args()
    text = args.lspci_output.read_text(encoding="utf-8") if args.lspci_output else None
    result = probe(text)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"probe-gpu: vendors={result['vendors']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
