# Disk stack, encryption, snapshots, and boot security (`#123`)

This document tracks the implemented disk, initramfs, bootloader, and security
baseline in `HorneroOS/installer`, together with the remaining VM and hardware
gates tracked under `installer#123`.

## Implemented in source & CI

1. **LUKS2 + `sd-encrypt` initramfs:**
   - `image/calamares/modules/partition.conf` sets `luksGeneration: luks2`,
     `preCheckEncryption: true`, and `enableLuksAutomatedPartitioning: true`
     (Calamares 3.4.3 / `cryptsetup` LUKS2 defaults to Argon2id PBKDF).
   - `image/calamares/modules/initcpiocfg.conf` enables `useSystemdHook: true`
     and appends `sd-encrypt`, `filesystems`, and `fsck`.
   - `image/calamares/configure-initcpio-encrypt.py` strips `encrypt` /
     `sd-encrypt` only when the target is positively unencrypted (no
     `/dev/mapper/` entry in `fstab` and no active `/etc/crypttab` entry).
   - `image/calamares/verify-install.py` fails closed if `sd-encrypt` appears
     without `systemd` in `/etc/mkinitcpio.conf`.
2. **ESP sizing & Btrfs subvolume layout:**
   - `partition.conf` sets `efi.recommendedSize: 1024MiB` (matching
     `system-allowlist.yaml` `systemdBootEspMiB: 1024` and `grubEspMiB: 1024`).
   - `image/calamares/modules/mount.conf` provisions `/@`, `/@home`,
     `/@cache`, `/@log`, `/@snapshots` (mounted at `/.snapshots`), and
     `/@swap`.
3. **Swap & zram:**
   - `apply-system-choices.py` writes `/etc/systemd/zram-generator.conf`
     (`zram-size = min(ram / 2, 4096)`, `compression-algorithm = zstd`) on both
     default and planned installs (`build-vm-image.sh` does the same for QCOW2
     appliances).
4. **CPU vendor microcode:**
   - `probe-gpu.py` (`probe_hardware`) detects `amd-ucode` / `intel-ucode` from
     `/proc/cpuinfo`.
   - `apply-system-choices.py` (`install_cpu_ucode`) installs the detected
     microcode package on planned online installs and raises on pacman failure.
5. **Btrfs boot-trial & confirmation hooks:**
   - `configure-recovery.py` seeds `/etc/snapper/configs/root` and registers
     `root` in `/etc/conf.d/snapper` when the opt-in `snapshots` capability is
     installed on Btrfs with `/.snapshots`.
   - `apply-system-choices.py` installs `hornero-boot-confirm.service` and
     `95-hornero-boot-trial.hook`.
6. **Secure Boot & TPM 2.0 readiness:**
   - `probe-gpu.py` (`detect_security_firmware`) reports UEFI `SecureBoot` state
     and `/dev/tpmrm0` / `/dev/tpm0` availability.
   - `apply-system-choices.py` deploys the isolated upstream-signed
     `systemd-boot-cachyos-signed` entry (`/boot/EFI/hornero-eac/`) when
     `eac-ready` is chosen, while `check_sbctl_no_resign()` forbids re-signing
     EAC binaries.

## Remaining Human & Disposable-VM Gates (`#123`)

1. **TPM 2.0 / FIDO2 (`systemd-cryptenroll`) live validation:**
   - LUKS2 + `sd-encrypt` unlocks post-install enrollment via
     `systemd-cryptenroll --tpm2-device=auto` or `--fido2-device=auto`.
   - Requires a disposable OVMF + `swtpm` vTPM 2.0 VM boot verifying unattended
     initramfs unlock with `sd-encrypt` kernel cmdline parameters.
2. **Limine + `limine-snapper-sync` evaluation & integration:**
   - Upstream Calamares 3.4.3 `bootloader` module does not ship an audited
     Limine backend, so Limine is not offered in `system-allowlist.yaml` yet
     (see `docs/calamares-provisional.md`).
   - Wiring Limine + `limine-snapper-sync` requires either a custom
     Calamares job or `shellprocess` integration plus disposable KVM proof of a
     cross-kernel Btrfs snapshot rollback with `/@home` preserved
     (`HorneroOS/hornero#179`, `HorneroOS/qa#100`, `HorneroOS/qa#102`).
3. **OVMF Secure Boot live ISO enrollment:**
   - Live ISO signing (`shim-signed` or documented `sbctl` enrollment) requires
     signing key custody and OVMF Secure Boot VM verification.
