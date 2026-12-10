#!/usr/bin/env bash
set -euo pipefail

# Never leave root-owned __pycache__ directories inside the repository when
# invoking Python validators, which would trip the clean-worktree guard.
export PYTHONDONTWRITEBYTECODE=1

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
usage() { printf 'Usage: %s --work NEW_EMPTY_PATH --output NEW_EMPTY_PATH [--product-source HORNEROS_REPO] [--iso-version VERSION] [--offline]\n' "$0" >&2; }
work=""
output=""
product_source=""
iso_version="${ISO_VERSION:-}"
offline=0
while (($#)); do
  case "$1" in
    --work) work=${2:?}; shift 2 ;;
    --output) output=${2:?}; shift 2 ;;
    --product-source) product_source=${2:?}; shift 2 ;;
    --iso-version) iso_version=${2:?}; shift 2 ;;
    --offline) offline=1; shift ;;
    *) usage; exit 2 ;;
  esac
done
if [[ -n "$iso_version" && ! "$iso_version" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "Invalid --iso-version / ISO_VERSION: $iso_version" >&2
  exit 2
fi
[[ -n "$work" && -n "$output" ]] || { usage; exit 2; }
for path in "$work" "$output"; do
  [[ ! -e "$path" && ! -L "$path" ]] || { echo "Refusing to reuse or overwrite path: $path" >&2; exit 1; }
done
work_path=$(realpath -m -- "$work")
output_path=$(realpath -m -- "$output")
[[ "$work_path" != "$output_path" && "$work_path" != "$output_path"/* && "$output_path" != "$work_path"/* ]] || {
  echo 'Work and output paths must be separate, non-nested directories.' >&2
  exit 1
}
work="$work_path"
output="$output_path"
[[ "${GITHUB_ACTIONS:-}" == "true" || "$(systemd-detect-virt --vm 2>/dev/null || true)" != none ]] || {
  echo 'ISO builds are allowed only inside a disposable VM or ephemeral CI runner, never on the host installation.' >&2
  exit 1
}
[[ $(id -u) -eq 0 ]] || { echo 'Run mkarchiso from root inside the disposable build VM.' >&2; exit 1; }
installer_revision=$(git -C "$ROOT" rev-parse --verify HEAD)
if [[ -z "${SOURCE_DATE_EPOCH:-}" ]]; then
  SOURCE_DATE_EPOCH=$(git -C "$ROOT" log -1 --format=%ct HEAD)
  export SOURCE_DATE_EPOCH
fi
[[ -z "$(git -C "$ROOT" status --porcelain --untracked-files=normal)" ]] || {
  echo 'Refusing to build from a dirty installer checkout; commit or discard local changes first.' >&2
  exit 1
}
jobs=${VJOBS:-2}
[[ "$jobs" =~ ^[1-2]$ ]] || { echo 'VJOBS must be 1 or 2.' >&2; exit 1; }
for tool in pacstrap mkinitcpio mkarchiso mksquashfs repo-add makepkg git python3 xorriso; do
  command -v "$tool" >/dev/null || { echo "Missing build tool: $tool" >&2; exit 1; }
done
python3 - <<'PY'
import importlib.util
import sys

required_modules = {"yaml": "python-yaml", "jsonschema": "python-jsonschema"}
missing = [
    package
    for module, package in required_modules.items()
    if importlib.util.find_spec(module) is None
]
if missing:
    print("Missing Python build dependencies: " + ", ".join(missing), file=sys.stderr)
    raise SystemExit(1)
PY
# A release image must be built from a Signal-era lock (installer#101): the
# preview32 ISO shipped a pre-Signal live session from a stale lock.
if [[ "${HORNEROS_ALLOW_PRE_SIGNAL_LOCK:-0}" != 1 ]]; then
  python3 "$ROOT/scripts/check-signal-lock.py" || {
    echo 'Refusing to build a pre-Signal image. Refresh installer.lock.yaml (docs/release-iso.md) or set HORNEROS_ALLOW_PRE_SIGNAL_LOCK=1 for a non-release test image.' >&2
    exit 1
  }
fi
mkdir -p "$work" "$output"
available_kib=$(df -Pk "$work" | awk 'NR == 2 { print $4 }')
(( available_kib >= 41943040 )) || {
  echo 'The build VM needs at least 40 GiB free on its work filesystem.' >&2
  exit 1
}
output_available_kib=$(df -Pk "$output" | awk 'NR == 2 { print $4 }')
(( output_available_kib >= 12582912 )) || {
  echo 'The build VM needs at least 12 GiB free on its output filesystem.' >&2
  exit 1
}
work_device=$(df -P "$work" | awk 'NR == 2 { print $1 }')
output_device=$(df -P "$output" | awk 'NR == 2 { print $1 }')
if [[ "$work_device" == "$output_device" ]] && (( available_kib < 54525952 )); then
  echo 'When work and output share a filesystem, the build VM needs at least 52 GiB free.' >&2
  exit 1
fi

export HORNEROS_INSTALLER_DISPOSABLE=1 VJOBS="$jobs"
profile="$work/profile"
product="$work/product"
package_work="$work/package-work"
repo="$work/local-repo"
arch=$(sed -n 's/^arch="\([A-Za-z0-9_]*\)"$/\1/p' "$ROOT/image/archiso/profiledef.sh")
[[ -n "$arch" ]] || { echo 'Could not determine the ISO architecture from profiledef.sh.' >&2; exit 1; }
export HORNEROS_PRODUCT_SOURCE="$product"
mkdir -p "$profile" "$product"
cp -a "$ROOT/image/archiso/." "$profile/"
install -d "$profile/calamares/modules" "$profile/calamares/branding"
install -Dm644 "$ROOT/image/calamares/settings.conf" "$profile/calamares/settings.conf"
cp -a "$ROOT/image/calamares/modules/." "$profile/calamares/modules/"
cp -a "$ROOT/image/calamares/branding/." "$profile/calamares/branding/"
install -Dm755 "$ROOT/image/calamares/configure-user-defaults.py" \
  "$profile/airootfs/usr/lib/hornero-installer/configure-user-defaults.py"
install -Dm644 "$ROOT/image/calamares/modules/hornero-workstation-profiles.json" \
  "$profile/airootfs/usr/lib/hornero-installer/hornero-workstation-profiles.json"
install -Dm755 "$ROOT/image/calamares/create-extra-users.py" \
  "$profile/airootfs/usr/lib/hornero-installer/create-extra-users.py"
install -Dm644 "$ROOT/image/calamares/extra-users-allowlist.yaml" \
  "$profile/airootfs/usr/lib/hornero-installer/extra-users-allowlist.yaml"
install -Dm755 "$ROOT/image/calamares/configure-greeter-session.py" \
  "$profile/airootfs/usr/lib/hornero-installer/configure-greeter-session.py"
install -Dm755 "$ROOT/image/calamares/configure-os-identity.py" \
  "$profile/airootfs/usr/lib/hornero-installer/configure-os-identity.py"
install -Dm755 "$ROOT/image/calamares/verify-install.py" \
  "$profile/airootfs/usr/lib/hornero-installer/verify-install.py"
install -Dm755 "$ROOT/image/calamares/configure-initcpio-encrypt.py" \
  "$profile/airootfs/usr/lib/hornero-installer/configure-initcpio-encrypt.py"
install -Dm755 "$ROOT/image/calamares/configure-recovery.py" \
  "$profile/airootfs/usr/lib/hornero-installer/configure-recovery.py"
install -Dm755 "$ROOT/image/calamares/offline-repo.py" \
  "$profile/airootfs/usr/lib/hornero-installer/offline-repo.py"
install -Dm755 "$ROOT/image/calamares/apply-system-plan.py" \
  "$profile/airootfs/usr/lib/hornero-installer/apply-system-plan.py"
install -Dm755 "$ROOT/image/calamares/apply-system-choices.py" \
  "$profile/airootfs/usr/lib/hornero-installer/apply-system-choices.py"
install -Dm644 "$ROOT/image/calamares/system-allowlist.yaml" \
  "$profile/airootfs/usr/lib/hornero-installer/system-allowlist.yaml"
install -Dm755 "$ROOT/image/calamares/probe-gpu.py" \
  "$profile/airootfs/usr/lib/hornero-installer/probe-gpu.py"
install -Dm755 "$ROOT/image/calamares/preselect-gpu.py" \
  "$profile/airootfs/usr/lib/hornero-installer/preselect-gpu.py"
install -Dm755 "$ROOT/image/calamares/configure-boot-theme.py" \
  "$profile/airootfs/usr/lib/hornero-installer/configure-boot-theme.py"
install -Dm644 "$ROOT/image/calamares/hornero-installer-repo.conf" \
  "$profile/airootfs/etc/pacman.d/hornero-installer.conf"
if [[ -n "$product_source" ]]; then
  cp -a "$product_source/." "$product/"
else
  revision=$(python3 - "$ROOT/installer.lock.yaml" <<'PY'
import sys
import yaml
print(yaml.safe_load(open(sys.argv[1], encoding="utf-8"))["product"]["revision"])
PY
)
  url=$(python3 - "$ROOT/installer.lock.yaml" <<'PY'
import sys
import yaml
print(yaml.safe_load(open(sys.argv[1], encoding="utf-8"))["product"]["repository"].removesuffix(".git"))
PY
)
  curl --fail --location --silent --show-error "$url/archive/$revision.tar.gz" -o "$work/product.tar.gz"
  tar -xzf "$work/product.tar.gz" --strip-components=1 -C "$product"
fi
candidate_args=()
if [[ "${HORNEROS_INSTALLER_CANDIDATE_STUDIO:-0}" == "1" ]]; then
  candidate_args+=(--candidate-studio)
  echo "Candidate build: Studio specialization candidate choices are included (testing only)."
fi
if [[ "${HORNEROS_INSTALLER_CANDIDATE_GAMING:-0}" == "1" ]]; then
  candidate_args+=(--candidate-gaming)
  echo "Candidate build: Gaming specialization candidate choices are included (testing only)."
fi
if [[ "${HORNEROS_INSTALLER_CANDIDATE_RECOVERY:-0}" == "1" ]]; then
  candidate_args+=(--candidate-recovery)
  echo "Candidate build: Desktop recovery candidate choice is included (testing only)."
fi
python3 "$ROOT/scripts/render-installer-catalogue.py" \
  --product-source "$product" \
  --cache-dir "$work/cache" \
  "${candidate_args[@]}" \
  --output "$profile/calamares/modules/packagechooser.conf"

snapshot=$(python3 - "$ROOT/installer.lock.yaml" <<'PY'
import sys
import yaml
print(yaml.safe_load(open(sys.argv[1], encoding="utf-8"))["arch"]["snapshot"])
PY
)
if [[ -z "$iso_version" ]]; then
  iso_version=$(date +%Y.%m)
fi
if [[ "$iso_version" =~ ^([0-9]{4})\.([0-9]{2})$ ]]; then
  iso_label_suffix="${BASH_REMATCH[1]:2:2}${BASH_REMATCH[2]}"
else
  iso_label_suffix=$(date -d "$snapshot" +%y%m)
fi
sed -i "s|@ARCH_SNAPSHOT@|$snapshot|g" "$profile/pacman.conf"
sed -i "s|@ARCH_SNAPSHOT@|$snapshot|g" \
  "$profile/airootfs/etc/pacman.d/hornero-installer-mirrorlist.conf"
sed -i "s/@ISOYYMM@/$iso_label_suffix/g; s/@ISOVERSION@/$iso_version/g" "$profile/profiledef.sh"
cat > "$work/pacman.conf" <<EOF
[options]
HoldPkg = pacman glibc
Architecture = auto
Color
CheckSpace
ParallelDownloads = 1
DisableDownloadTimeout
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Optional

[core]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch

[extra]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch

[multilib]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
EOF
export PACMAN_CONF="$work/pacman.conf"
export HORNEROS_CALAMARES_CONFIG="$profile/calamares"
bash "$ROOT/scripts/build-package-repository.sh" --work "$package_work" --repository "$repo"
python3 "$ROOT/scripts/check-installer.py" \
  --config-root "$profile/calamares" \
  --schema-root "$package_work/installer-source/packaging/calamares/src/calamares/src/modules"
install -d "$profile/airootfs/usr/share/hornero-installer/repo"
cp -a "$repo/." "$profile/airootfs/usr/share/hornero-installer/repo/"
# Offline support is opt-in at build time: without --offline the image
# is the online-only installer build. With it, the full closure
# of every selectable package (compositions + netinstall leaves) is
# downloaded from the same pinned snapshot into a file:// repository
# the launcher may offer when no network is detected.
if [[ "$offline" == 1 ]]; then
  python3 "$ROOT/scripts/offline-repo.py" packages \
    --compositions "$profile/calamares/modules/compositions.json" \
    --netinstall "$profile/calamares/modules/netinstall.conf" \
    > "$work/offline-packages.txt"
  bash "$ROOT/scripts/build-offline-repo.sh" \
    --pacman-conf "$work/pacman.conf" \
    --packages "$work/offline-packages.txt" \
    --snapshot "$snapshot" \
    --output "$work/offline-repo"
fi
cat > "$work/build-repo.conf" <<EOF
[hornero-installer]
SigLevel = Optional TrustAll
Server = file://$repo
EOF
cat > "$work/target-pacman.conf" <<EOF
[options]
HoldPkg = pacman glibc
Architecture = auto
Color
CheckSpace
ParallelDownloads = 1
DisableDownloadTimeout
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Optional
Include = $work/build-repo.conf

[core]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch

[extra]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch

[multilib]
Server = https://archive.archlinux.org/repos/$snapshot/\$repo/os/\$arch
EOF
target="$work/target-root"
mkdir "$target"
mapfile -t base_packages < <(python3 - "$product/editions/catalogue.yaml" <<'PY'
import sys
import yaml
for package in yaml.safe_load(open(sys.argv[1], encoding="utf-8"))["base"]["packages"]:
    print(package)
PY
)
# Emergency cleanup runs in the installed target even if package selection
# fails before Calamares can install the full Desktop package set.
base_packages+=(python)
_retry_net() {
  local attempt=1 max_attempts=5 delay=15
  while true; do
    if "$@"; then
      return 0
    fi
    if (( attempt >= max_attempts )); then
      echo "Command failed after $max_attempts attempts: $*" >&2
      return 1
    fi
    echo "Retrying after transient ALA download error (attempt $((attempt + 1))/$max_attempts in ${delay}s)..." >&2
    sleep "$delay"
    attempt=$((attempt + 1))
    delay=$((delay + 15))
  done
}

_retry_net pacstrap -C "$work/target-pacman.conf" -c -M "$target" "${base_packages[@]}"
install -Dm644 "$profile/airootfs/etc/pacman.conf" "$target/etc/pacman.conf"
install -Dm644 "$profile/airootfs/etc/pacman.d/hornero-installer-mirrorlist.conf" "$target/etc/pacman.d/hornero-installer-mirrorlist.conf"
install -Dm644 "$ROOT/image/calamares/hornero-installer-repo.conf" \
  "$target/etc/pacman.d/hornero-installer.conf"
install -Dm755 "$ROOT/image/calamares/cleanup-package-source.py" "$target/usr/lib/hornero-installer/cleanup-package-source.py"
install -d "$target/usr/share/hornero-installer/repo"
mksquashfs "$target" "$work/base.sqfs" \
  -noappend -comp zstd -Xcompression-level 8 -processors "$jobs"

repo_config="$work/hornero-installer.conf"
cat > "$repo_config" <<EOF
[hornero-installer]
SigLevel = Optional TrustAll
Server = file://$repo
EOF
sed "s|Include = /etc/pacman.d/hornero-installer.conf|Include = $repo_config|" \
  "$profile/pacman.conf" > "$work/archiso-pacman.conf"
sed -i "s|pacman_conf=\"pacman.conf\"|pacman_conf=\"$work/archiso-pacman.conf\"|" "$profile/profiledef.sh"

_retry_net mkarchiso -v -w "$work/archiso-work" -o "$output" "$profile"
iso=$(find "$output" -maxdepth 1 -type f -name '*.iso' -print -quit)
[[ -n "$iso" ]] || { echo 'mkarchiso completed without producing an ISO.' >&2; exit 1; }
# Keep the installer payload on ISO9660 rather than inside the live airootfs.
# Calamares loop-mounts this SquashFS image; nesting its loop device under the
# loop-mounted Archiso airootfs is rejected by the Linux loop driver.
enriched_iso="$output/.horneroos-with-base.iso"
xorriso_args=(-map "$work/base.sqfs" "/hornero/$arch/base.sqfs")
if [[ "$offline" == 1 ]]; then
  xorriso_args+=(-map "$work/offline-repo" "/hornero/$arch/offline-repo")
fi
xorriso -indev "$iso" -outdev "$enriched_iso" \
  "${xorriso_args[@]}" \
  -boot_image any replay -commit
mv -- "$enriched_iso" "$iso"
sha256sum "$iso" > "$iso.sha256"
python3 - "$ROOT/installer.lock.yaml" "$profile/calamares/modules/compositions.json" "$iso" "$installer_revision" <<'PY'
import hashlib
import json
import sys
from pathlib import Path
import yaml

lock = yaml.safe_load(open(sys.argv[1], encoding="utf-8"))
choices = json.load(open(sys.argv[2], encoding="utf-8"))
artifact = Path(sys.argv[3])
hasher = hashlib.sha256()
with artifact.open("rb") as image_file:
    for chunk in iter(lambda: image_file.read(4 * 1024 * 1024), b""):
        hasher.update(chunk)
digest = hasher.hexdigest()
manifest = {
    "installerRevision": sys.argv[4],
    "productRevision": lock["product"]["revision"],
    "calamaresVersion": lock["calamares"]["version"],
    "archSnapshot": lock["arch"]["snapshot"],
    "aurRecipes": lock["aur"]["packages"],
    "installChoices": choices["options"],
    "artifact": artifact.name,
    "sha256": digest,
    "status": "supported",
}
artifact.with_suffix(artifact.suffix + ".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
PY
if [[ "$offline" == 1 ]]; then
  python3 - "$iso.manifest.json" "$work/offline-repo/offline-manifest.json" <<'PY'
import json
import sys
manifest = json.load(open(sys.argv[1], encoding="utf-8"))
offline = json.load(open(sys.argv[2], encoding="utf-8"))
manifest["offlineRepository"] = {
    "repo": offline["repo"],
    "archSnapshot": offline["archSnapshot"],
    "packageCount": offline["packageCount"],
    "totalBytes": offline["totalBytes"],
}
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump(manifest, handle, indent=2)
    handle.write("\n")
PY
fi
printf 'Built HorneroOS installer media: %s\n' "$iso"
