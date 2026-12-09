# ADR: `aarch64` & Asahi Linux Feasibility (`#126`)

- **Status:** Accepted (deferred until `aarch64` package mirror & hardware CI
  exist)
- **Date:** 2026-12-09
- **Issue:** `HorneroOS/installer#126`

## Context

HorneroOS currently hardcodes `arch="x86_64"` across
`image/archiso/profiledef.sh`, `installer.lock.yaml`, and
`scripts/check-installer.py`. Meanwhile, `HorneroOS/hornero` already builds
`horneroctl-linux-arm64` binaries in its release workflow, raising the question
of whether the live ISO, Calamares installer, and "Try HorneroOS" VM appliance
can ship `aarch64` images (for Apple Silicon UTM/HVF and Asahi Linux).

## Evaluation

1. **CLI & Go/V Layer (`horneroctl`):**
   - `horneroctl-linux-arm64` is already compiled and published.
2. **Core Desktop & Compositor Stack on Arch Linux ARM (`aarch64`):**
   - Arch Linux ARM (`ALARM`) lacks an official `archive.archlinux.org`
     date-pinned snapshot mirror comparable to `x86_64`, breaking deterministic
     `installer.lock.yaml` snapshot builds.
   - Packaging status for `quickshell`, `hyprland`, `niri`, and `calamares`
     requires self-hosted `aarch64` AUR/pkgbuild runners (no GitHub-hosted Arch
     `aarch64` runners exist without emulation).
   - Asahi Linux (`aarch64` Apple Silicon bare metal) relies on custom kernel
     (`linux-asahi`), Mesa (`mesa-asahi`), `u-boot` + `m1n1` stage-1/2 boot
     chains, and Asahi-specific firmware extraction rather than standard UEFI
     `archiso`.
3. **UTM / QEMU `aarch64` VM Appliance:**
   - Apple Silicon Macs can run `x86_64` QCOW2 images via QEMU TCG/UTM today
     (slower) or native `aarch64` QCOW2 once `aarch64` package repos exist.

## Decision

Keep `x86_64` as the sole supported ISO and QCOW2 architecture in
`installer.lock.yaml` and `profiledef.sh` for `v0.3.0`. Treat `aarch64` as a
separate future track gated on:

1. Provisioning a deterministic `aarch64` package repository mirror or
   cross/native build runner.
2. Validating `quickshell`, `hyprland`, `niri`, and `calamares` builds on
   `aarch64`.
3. Adding an `aarch64` QEMU/UTM appliance target in `scripts/build-vm-image.sh`
   before attempting bare-metal `m1n1`/Asahi support.
