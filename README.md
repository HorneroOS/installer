# HorneroOS installer

[![installer-config](https://github.com/HorneroOS/installer/actions/workflows/installer-config.yml/badge.svg)](https://github.com/HorneroOS/installer/actions/workflows/installer-config.yml)
[![lint](https://github.com/HorneroOS/installer/actions/workflows/lint.yml/badge.svg)](https://github.com/HorneroOS/installer/actions/workflows/lint.yml)
[![License: MIT](https://img.shields.io/github/license/HorneroOS/installer)](LICENSE)

Installer, live ISO profile, and preinstalled QCOW2 VM image builder for
HorneroOS, the Arch-based workstation operating-system family (Desktop ·
Studio · Gaming).

> [!NOTE]
> **v0.2.0 release (`horneroos-2026.11-x86_64.iso` and
> `horneroos-0.2.0-desktop-qemu-x86_64.qcow2.zst`).** Desktop, Studio, and
> Gaming with Hyprland and Niri are all at `supported` maturity. Always back
> up important data before partitioning or erasing disks.

## Scope

This repository owns the **program and workflow that installs HorneroOS**:
disk partitioning, filesystems (ext4 and Btrfs with optional LUKS2 encryption),
bootloader configuration, user creation, locale/timezone, hardware detection,
and package/profile selection, alongside the Archiso live-medium profile and
the deterministic QEMU/KVM VM image builder:

- `image/calamares` = the Calamares 3.4.3 installer configuration, custom
  Hornero viewmodules, and Signal branding.
- `image/archiso` = the bootable HorneroOS live installation medium
  (`horneroos-2026.11-x86_64.iso`).
- `scripts/build-vm-image.sh` = the deterministic preinstalled QCOW2 VM image
  builder (`horneroos-0.2.0-desktop-qemu-x86_64.qcow2.zst`).

## Implementation status

HorneroOS `v0.2.0` ships a **Calamares 3.4.3** graphical installer inside the
live HorneroOS Desktop (Hyprland) session. It is validated across UEFI and
legacy BIOS KVM virtual machines (encrypted LUKS2 and unencrypted installs,
online and offline installation paths) and is daily-driven on physical
hardware across 3+ machines.

Looking ahead, [Panda Foss](https://github.com/PandaFoss) is developing a
future custom HorneroOS installer on the longer-term roadmap; until that
successor ships and passes full release acceptance, Calamares 3.4.3 in this
repository is the supported `v0.2.0` installation path.

The canonical edition and package composition model lives in
[`HorneroOS/hornero`'s `editions/catalogue.yaml`](https://github.com/HorneroOS/hornero/blob/main/editions/catalogue.yaml).
The installer reads the catalogue and runs `scripts/resolve-edition.py` from
the same pinned Hornero commit. In `v0.2.0`:

- **Editions (`supported`)**: HorneroOS Desktop, HorneroOS Studio, HorneroOS Gaming.
- **Compositors (`supported`)**: Hyprland (default) and Niri.
- **Planned / hidden**: Server, Agents, and `labwc` remain `planned` and are
  not offered in the release installer.

## Appearance

Calamares branding, the live medium, and the installed desktop follow
[Hornero Signal](https://github.com/HorneroOS/docs/blob/main/development/rfc-0001-hornero-signal.md)
(Signal Night roles, `hornero-signal-night` theme, Cockpit shell preset, and
IBM Plex from `ttf-ibm-plex`); see
[the branding sources](image/calamares/branding/hornero/SOURCES.md).

## Release artifacts (`v0.2.0`)

Download and verify the `v0.2.0` release artifacts (with `.sha256` checksums
and manifests) from the
[HorneroOS website install page](https://www.horneroos.com/install) or the
[HorneroOS `v0.2.0` release](https://github.com/HorneroOS/hornero/releases/tag/v0.2.0):

- **Live Installer ISO**: `horneroos-2026.11-x86_64.iso` (plus `.sha256` and
  `.manifest.json`)
- **Preinstalled QEMU/KVM Image**:
  `horneroos-0.2.0-desktop-qemu-x86_64.qcow2.zst` (plus `.sha256` and
  `.manifest.json`)

Report installation issues in this repository's issue tracker.

## Development checks

In [`installer.lock.yaml`](installer.lock.yaml), `apiVersion` identifies the
lock format. Review these five inputs before refreshing a pin.

- `product` pins a `HorneroOS/hornero` commit. `catalogueSha256` covers
  `editions/catalogue.yaml` and `resolverSha256` covers
  `scripts/resolve-edition.py` at that commit. Refresh all three together.
- `arch` selects the Arch archive snapshot and architecture.
- `calamares` pins the installer version, source revision and archive checksum.
- `profileMedia` ties the website preview to the packaged screenshot with
  separate source and output hashes.
- `aur.packages` pins each package version and packaging commit, including any
  repository or subdirectory override.

Run these checks from the repository root on Linux with Python 3.12, Bash
and a checkout that preserves symlinks. They require no ISO build or VM.

```sh
work=$(mktemp -d)
python3 -m venv "$work/venv"
. "$work/venv/bin/activate"
python3 -m pip install PyYAML jsonschema pytest
python3 scripts/check-signal-lock.py
python3 scripts/check-installer.py
bin=image/archiso/airootfs/usr/local/bin
printf '%s\0' scripts/*.sh "$bin/hornero-installer-start" \
  "$bin/hornero-installer-run" | xargs -0 -n 1 bash -n
python3 -m pytest tests/ -q
```

The Signal check catches old or retired package pins. The installer check
validates the checked-in configuration. Run `bash -n` once per file because
`bash -n scripts/*.sh` only parses the first expanded script. For the
[CI schema and render checks](.github/workflows/installer-config.yml), follow the
[lock sync and render steps](docs/install-stages.md#sync-the-installer-lock)
to verify the product files and compare generated modules. That guide also
covers the Calamares schemas and local `--allow-unpinned-source` previews.

### Building an ISO

`scripts/build-iso.sh` requires a disposable Arch VM with
40 GiB free for work and 12 GiB for output (52 GiB if both share a
filesystem), and limits compilation/compression to two workers (`VJOBS=2`).
The `python-yaml` and `python-jsonschema` Arch packages are required alongside
the Archiso build tools; the builder checks these dependencies before doing
package or image work. Building packages or images never runs against the
host installation.

Maintainers cutting a release ISO: [building and releasing a Signal ISO](docs/release-iso.md).

See [the Calamares guide and test matrix](docs/calamares-provisional.md) for
installation architecture, recovery notes, and historical validation records.

## Contribution intake and planning

Installer issues use the shared HorneroOS organization forms for bugs,
features, documentation, and engineering tasks. This repository intentionally
does not define a local `ISSUE_TEMPLATE` directory, so GitHub inherits the
organization defaults. The `label-sync` workflow keeps the shared labels
available here without deleting installer-specific labels.

The public [HorneroOS Installer project](https://github.com/orgs/HorneroOS/projects/1)
tracks installation outcomes, acceptance evidence, and the future custom
installer transition.

## License

[MIT](LICENSE).

---

[Website](https://www.horneroos.com) ·
[Docs](https://www.horneroos.com/docs) ·
[Install HorneroOS](https://www.horneroos.com/install) ·
[`HorneroOS/hornero`](https://github.com/HorneroOS/hornero) ·
[Issues](https://github.com/HorneroOS/installer/issues) ·
[License](LICENSE)
