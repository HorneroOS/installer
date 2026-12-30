# Installation stages

The provisional installer uses Calamares. This map describes the modules in
`image/calamares/settings.conf` and the data each stage is expected to own. It
is not a claim that every recovery and preflight behavior is complete. The
published v0.2.0-preview32 ISO passed disposable-VM installation
validation (Desktop, Studio and Gaming, UEFI, unencrypted).
LUKS-encrypted installs, legacy BIOS, Niri sessions and copytoram were
not run on this artifact and are not carried forward as passed.
The earlier R11 record reached an authenticated desktop on BIOS; on
UEFI it reached the installed login screen, but authentication remains
unverified there. Installed package/profile parity and cleanup after a
simulated package-install failure
also remain unverified. See the [R11 evidence and exact artifact identity](r11-validation.md)
and [acceptance issue #11](https://github.com/HorneroOS/installer/issues/11).

## Calamares flow

1. **Disk and filesystems** — `partition`, `mount` review the disk layout,
   filesystems and encryption, then mount the target. No operation is
   preselected. Confirming a partition operation can erase data; the installer
   cannot roll back a disk operation.
2. **Base system** — `unpackfs` mounts the base SquashFS stored at the root of
   the ISO filesystem and unpacks it into the target root. Keeping this source
   outside Archiso's live SquashFS avoids an unsupported nested loop mount. If
   it fails, stop and retain Calamares logs; the target may be incomplete.
3. **Machine and locale** — `machineid`, `locale`, `keyboard`, `localecfg` and
   `fstab` write the machine identity, locale, input and mount configuration.
   A module failure means the system is not installed.
4. **Network and packages** — `shellprocess@resolver` binds the live session's
   working `/etc/resolv.conf` into the unpacked target immediately before
   `packages`, which runs pacman inside that target's chroot. The resolver file
   is not copied into the installed system. After the package attempt,
   emergency-capable `shellprocess@resolver-cleanup` unmounts the bind, then
   `shellprocess@cleanup` removes the temporary package repository configuration
   and restores Arch mirrors. Both cleanup jobs also run after package failure;
   VM acceptance verifies their behavior on success and on cancellation
   (preview30, end to end). A simulated package-install failure remains
   unverified, as the gate list below records.
5. **User and services** — `users` creates the named account, then
   `shellprocess@user-defaults` seeds Exo's package-provided terminal helper
   into each new home without replacing an existing user override.
   `services-systemd` enables edition services. Do not claim completion if
   any of these stages fails.
6. **Boot files** — `initcpiocfg` and `initcpio` configure filesystem/encryption
   hooks and build Arch initramfs images with `mkinitcpio`. The `encrypt` hook
   is placed after `block` and before `filesystems`, so an encrypted root is
   unlocked before the initramfs mounts it. `grubcfg` writes LUKS device and
   mapper-root parameters into GRUB's kernel command line before `bootloader`
   installs the firmware-specific GRUB targets. The EFI System Partition
   mounted at `/boot` stays unencrypted; no LUKS key is embedded in its
   initramfs. The Debian-only `initramfs` module is deliberately excluded.
   Firmware or mount failures can leave a target that does not boot.
7. **Unmount and finish** — `umount`, `finished` unmount the target and show
   completion. Report unmount errors accurately; reboot remains the user's
   choice and is never automatic.

The Welcome, Locale, Keyboard, Partition, Users, Edition and Summary pages are
shown before execution. The Welcome page checks RAM, power, root access and
screen size. It omits Calamares' built-in storage check because that check only
measures whole-device capacity; it does not measure free space or the selected
install layout. The profile still lacks an automated minimum-space check for
the selected target, so review the partition summary before confirming.

Calamares runs through a fixed root-owned launcher with detailed local logging.
When the installer exits, the launcher copies the session log to
`/var/log/hornero-installer/session.log`, readable by the live account. This
makes failed pre-installation stages diagnosable without widening the live
user's sudo permissions. The log stays local and is not uploaded automatically.

## Edition source of truth

Edition identity, package composition, compositor selection and maturity are
owned by [`HorneroOS/hornero`](https://github.com/HorneroOS/hornero), not by
this repository. `installer.lock.yaml` pins the catalogue revision plus the
catalogue and resolver hashes; `scripts/render-installer-catalogue.py` derives
the Calamares options from that resolver. The installer does not copy edition
inheritance, maturity or package lists into a second hand-maintained catalogue.

Only compositions whose catalogue maturity permits installation appear.
Experimental backends are clearly labeled and cannot become the default;
planned editions remain hidden until their product and install paths have
passed acceptance.

Manual opt-in Studio applications (for example the experimental ArtCraft
Launcher) are never part of an installer package list and are never
downloaded by Calamares. The installer only records the selection: the
installed profile's `studioSelection` is seeded to
`~/.config/hornero/studio-selection.json` for `horneroctl`, and the actual
install is a later, user-approved manual step outside the installer
(HorneroOS/hornero `docs/studio-artcraft.md`). Cancel or failure of that
later step does not affect the installed system.

### Sync the installer lock

Use [`installer.lock.yaml`](../installer.lock.yaml) to reproduce an installer
without following the tip of the product repository. Run the
[development checks](../README.md#development-checks) first. Use the same
shell, `$work` directory and virtual environment from the installer root.

1. In a sibling `../hornero` checkout, select the `HorneroOS/hornero` release
   commit for `product.revision`. For a dry run, use the current locked commit.
   From the installer root, read its full revision and hash the two Git blobs.

   ```sh
   git -C ../hornero rev-parse HEAD
   git -C ../hornero show HEAD:editions/catalogue.yaml > "$work/catalogue.yaml" &&
     sha256sum "$work/catalogue.yaml"
   git -C ../hornero show HEAD:scripts/resolve-edition.py > "$work/resolver.py" &&
     sha256sum "$work/resolver.py"
   ```

2. Compare the results, in order, with `product.catalogueSha256` and
   `product.resolverSha256`. For an intentional update, change the revision
   and both digests together. Check the kernel providers and performance
   profiles against `product.compatibleCatalogueSchema`. The renderer checks
   the file hashes before running the resolver, including on a cache hit.
3. Review the other inputs separately. `arch` fixes the package snapshot and
   architecture. `calamares` identifies the installer source and the archive
   used for schema checks. `profileMedia` records the website revision and
   hashes for the source image and packaged preview. `aur.packages` pairs
   each package version with its packaging commit. See the
   [release checklist](release-iso.md) when refreshing those pins.

To reproduce the [CI render checks](../.github/workflows/installer-config.yml),
use a fresh temporary directory. The first render downloads the locked
product source. The second reuses the private cache.

```sh
out=$(mktemp -d)
python3 scripts/render-installer-catalogue.py \
  --cache-dir "$work/product-cache" --output "$out/packagechooser.conf" \
  --profile-packages-dir "$out/profile-packages"
python3 scripts/render-netinstall.py \
  --cache-dir "$work/product-cache" --output "$out/netinstall.conf"
cmp image/calamares/modules/packagechooser.conf "$out/packagechooser.conf"
cmp image/calamares/modules/compositions.json "$out/compositions.json"
cmp image/calamares/modules/netinstall.conf "$out/netinstall.conf"
```

An unchanged lock should yield three silent comparisons. For a pin update,
review the differences and commit the affected module files with the lock.
Run the checks again against those files. The per-composition package recipes
stay in the temporary directory.

Some render tests skip when the product source is absent. With a clean
sibling checkout at the locked commit, include them with
`HORNEROS_PRODUCT_SOURCE=../hornero python3 -m pytest tests/ -q`.

For a local experiment with an unreleased checkout, preview the chooser
in its own directory.

```sh
python3 scripts/render-installer-catalogue.py \
  --product-source ../hornero --allow-unpinned-source \
  --output "$work/preview/packagechooser.conf"
```

`--product-source` alone still verifies both hashes. Only the catalogue
renderer accepts `--allow-unpinned-source`, and it requires a local source.
The preview's `compositions.json` still records the locked revision. Keep
preview files out of a pin update and rerun the verified render above.

### Check the Calamares schemas

CI also checks the local configuration against the pinned Calamares schemas.
From the same shell, verify the archive before extracting it.

```sh
url=$(python3 -c 'import yaml; print(yaml.safe_load(open("installer.lock.yaml"))["calamares"]["archive"])')
sha=$(python3 -c 'import yaml; print(yaml.safe_load(open("installer.lock.yaml"))["calamares"]["sha256"])')
curl -fsSL "$url" -o "$work/calamares.tar.gz" &&
  printf '%s  %s\n' "$sha" "$work/calamares.tar.gz" | sha256sum --check &&
  mkdir "$work/calamares" &&
  tar -xzf "$work/calamares.tar.gz" --strip-components=1 -C "$work/calamares" &&
  python3 scripts/check-installer.py --schema-root "$work/calamares/src/modules"
```

These checks cover configuration and generated files. Boot and installation
results require separate [installation acceptance](#installation-acceptance).

## State ownership

Target files and package state should be traceable to a Calamares stage and the
repository that owns the content (`config`, `hornero`, `shell`, or `greeter`).
The image artifact records the exact installer commit, product composition,
package-source provenance and checksum. The build refuses an installer
checkout with uncommitted files so the recorded revision identifies the actual
source. The selected edition also installs its generated
`hornero-profile-*` package, which owns `/usr/lib/hornero/system-profile.json`;
`horneroctl system info` reads that immutable composition record and reports
the active session compositor separately. The installer does not yet emit a
complete written-path manifest.
That manifest remains a release gate before the official installer claims
configuration-drift reconciliation.

## Installation acceptance

A built image is not accepted from a successful render or ISO build alone.
The R11 evidence records completed encrypted installations and successful
first boots through the login surface in both disposable firmware modes. BIOS
login reached the desktop; UEFI authentication remains unverified. Calamares
cleaned target mounts after successful installs, and a cancelled UEFI package
transaction returned to the live desktop with no temporary target or resolver
mounts. The following gates remain open:

- Verify the installed profile revision and package set against the pinned
  Hornero composition resolver in both installed VMs.
- Run a disposable simulated package-install failure and verify repository
  configuration, mirrors, and temporary mounts are cleaned up.
- Complete and validate the installer written-path manifest before claiming
  configuration-drift reconciliation.

The exact source revisions, ISO checksum, firmware evidence, and acceptance
status are maintained in the [R11 validation record](r11-validation.md).
Until the remaining gates pass—and Panda Foss completes the official
installer acceptance—the Calamares image remains provisional. It is not
a supported installer for physical hardware, which has not been
validated, and it must not be treated as a safe installer for a
personal computer or homelab server.
