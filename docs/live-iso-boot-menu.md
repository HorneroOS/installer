# Live ISO boot menu

The live ISO has two boot paths (`image/archiso/profiledef.sh`):

| Firmware | Loader | Themed |
|---|---|---|
| BIOS | syslinux `vesamenu.c32` | **Yes** - Hornero Signal (`image/archiso/syslinux/`) |
| UEFI | GRUB (`uefi.grub`) | **Yes** - Hornero Signal (`image/archiso/grub/`) |

## BIOS (syslinux)

`image/archiso/syslinux/syslinux.cfg` selects the graphical menu and Signal
Night colours; `splash.png` (800 x 600) carries the bird mark, the
`HORNEROOS · INSTALLER` eyebrow with the registration tick, the La Plata
diagonal and the key hint. archiso copies `splash.png` from this directory into
the ISO's `syslinux/`. Syslinux cannot draw the on-air accent bar, so the
selected row is a raised block and the amber lives in the artwork.

`splash.png` is generated, not hand-edited. Source of truth:
`HorneroOS/config` `desktop/boot/art/iso-splash.svg`, rendered with
`scripts/render-boot-assets.sh --out DIR` (`DIR/iso/splash.png`). To refresh,
render from the config revision pinned in `installer.lock.yaml` and replace the
file.

Verified with real syslinux 6.04 + SeaBIOS in QEMU (menu drawn from a FAT disk
carrying the exact `syslinux.cfg` and `splash.png`, archiso placeholders
substituted). Not verified: a full `mkarchiso` build and a boot of the resulting
ISO (maintainer-only, see `docs/release-iso.md`).

## UEFI (`uefi.grub`)

`image/archiso/profiledef.sh` selects `bootmodes=('bios.syslinux' 'uefi.grub')`.
`image/archiso/grub/grub.cfg` and `image/archiso/grub/loopback.cfg` configure
`gfxterm`, load the IBM Plex `.pf2` fonts, and apply the Hornero Signal GRUB
theme staged at `image/archiso/grub/themes/hornero-signal/` (rendered from
`HorneroOS/config` `desktop/boot/` via `scripts/render-boot-assets.sh`). Both
standard and Safe Graphics (`nomodeset WLR_RENDERER=pixman`) boot entries are
provided while preserving `%INSTALL_DIR%`, `%ARCH%`, `%ARCHISO_UUID%`, and
`%KERNEL_PARAMS%` placeholders.

The legacy `image/archiso/efiboot/` entries remain in the tree as historical
reference only. Full `mkarchiso` ISO assembly and UEFI OVMF boot capture
remain gated on the disposable build/QA VM pass (`installer#11`,
`installer#102`, `installer#107`).
