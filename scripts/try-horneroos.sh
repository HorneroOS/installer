#!/usr/bin/env bash
# One-command "Try HorneroOS" QCOW2 appliance launcher (#126).
# Supports local .qcow2/.qcow2.zst images or CDN download URL resolution,
# SHA-256 + GPG verification, ephemeral CoW overlays, Linux KVM, and macOS HVF.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)

usage() {
  cat <<'EOF'
Usage: try-horneroos.sh [OPTIONS]

Launch a HorneroOS QCOW2 VM appliance on Linux (QEMU/KVM) or macOS (QEMU HVF).

Options:
  --image PATH            Local .qcow2 or .qcow2.zst disk image
  --version VERSION       Release version for CDN lookup (default: 0.3.0)
  --edition EDITION       Edition: desktop | studio | gaming (default: desktop)
  --cdn-base-url URL      CDN base URL (default: $HORNERO_CDN_BASE_URL or https://releases.horneroos.com)
  --verify-sha256 FILE    Verify image against a .sha256 checksum file
  --verify-gpg SIG        Verify image against a detached .asc signature
  --pubkey FILE           GPG public key file for --verify-gpg
  --ram SIZE              Guest RAM (default: 4G)
  --cpus COUNT            Virtual CPU cores (default: 4)
  --gpu MODE              GPU mode: auto | virgl | virtio | software (default: auto)
  --ephemeral             Boot via temporary CoW overlay without modifying --image
  --output-dir DIR        Directory for downloaded/decompressed images (default: $XDG_CACHE_HOME/hornero-try or ~/.cache/hornero-try)
  --dry-run               Print resolved metadata, verification, and QEMU command without booting
  -h, --help              Show this help message
EOF
}

die() {
  printf 'try-horneroos: %s\n' "$*" >&2
  exit 1
}

image=""
version="0.3.0"
edition="desktop"
cdn_base_url="${HORNERO_CDN_BASE_URL:-https://releases.horneroos.com}"
verify_sha256=""
verify_gpg=""
pubkey=""
ram="4G"
cpus="4"
gpu="auto"
ephemeral=0
output_dir="${XDG_CACHE_HOME:-${HOME:-/tmp}/.cache}/hornero-try"
dry_run=0

while (($#)); do
  case "$1" in
    --image)
      image="${2:?--image requires a path}"
      shift 2
      ;;
    --version)
      version="${2:?--version requires a version}"
      shift 2
      ;;
    --edition)
      edition="${2:?--edition requires an edition}"
      shift 2
      ;;
    --cdn-base-url)
      cdn_base_url="${2:?--cdn-base-url requires a URL}"
      shift 2
      ;;
    --verify-sha256)
      verify_sha256="${2:?--verify-sha256 requires a file}"
      shift 2
      ;;
    --verify-gpg)
      verify_gpg="${2:?--verify-gpg requires a signature file}"
      shift 2
      ;;
    --pubkey)
      pubkey="${2:?--pubkey requires a public key file}"
      shift 2
      ;;
    --ram)
      ram="${2:?--ram requires a size}"
      shift 2
      ;;
    --cpus)
      cpus="${2:?--cpus requires a count}"
      shift 2
      ;;
    --gpu)
      gpu="${2:?--gpu requires a mode}"
      shift 2
      ;;
    --ephemeral)
      ephemeral=1
      shift
      ;;
    --output-dir)
      output_dir="${2:?--output-dir requires a directory}"
      shift 2
      ;;
    --dry-run)
      dry_run=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'try-horneroos: unknown option: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$edition" in
  desktop|studio|gaming) ;;
  *) die "invalid edition '$edition' (expected desktop, studio, or gaming)" ;;
esac

[[ "$cpus" =~ ^[1-9][0-9]*$ ]] || die "invalid --cpus value: $cpus"
ram_upper="${ram^^}"
if [[ "$ram_upper" =~ ^([0-9]+)G$ ]]; then
  ram_mb=$(( BASH_REMATCH[1] * 1024 ))
elif [[ "$ram_upper" =~ ^([0-9]+)M$ ]]; then
  ram_mb="${BASH_REMATCH[1]}"
else
  die "invalid --ram value '$ram' (expected e.g. 4G or 4096M)"
fi

case "$gpu" in
  auto|virgl|virtio|software) ;;
  *) die "invalid --gpu mode '$gpu' (expected auto, virgl, virtio, or software)" ;;
esac

if [[ -z "$image" ]]; then
  meta_json=$(
    python3 "$ROOT/scripts/release-artifacts.py" appliance-metadata \
      --version "$version" \
      --edition "$edition" \
      --cdn-base-url "$cdn_base_url"
  )
  if (( dry_run )); then
    printf '%s\n' "$meta_json"
    exit 0
  fi
  mapfile -t dl < <(
    python3 -c '
import json, sys
m = json.loads(sys.argv[1])
print(m["artifact"])
print(m["download"]["artifact"])
print(m["download"]["sha256"])
' "$meta_json"
  )
  mkdir -p "$output_dir"
  image="$output_dir/${dl[0]}"
  sha_dl="$output_dir/${dl[0]}.sha256"
  curl --fail --location --silent --show-error "${dl[1]}" -o "$image"
  curl --fail --location --silent --show-error "${dl[2]}" -o "$sha_dl"
  if [[ -z "$verify_sha256" ]]; then
    verify_sha256="$sha_dl"
  fi
fi

if [[ ! -f "$image" && "$dry_run" -eq 0 ]]; then
  die "image file not found: $image"
fi

if [[ -n "$verify_sha256" || -n "$verify_gpg" ]]; then
  verify_args=(python3 "$ROOT/scripts/release-artifacts.py" verify --artifact "$image")
  [[ -n "$verify_sha256" ]] && verify_args+=(--sha256 "$verify_sha256")
  [[ -n "$verify_gpg" ]] && verify_args+=(--signature "$verify_gpg")
  [[ -n "$pubkey" ]] && verify_args+=(--pubkey "$pubkey")
  if (( dry_run )); then
    printf '[dry-run] verify:'
    printf ' %q' "${verify_args[@]}"
    printf '\n'
  else
    "${verify_args[@]}" >/dev/null
  fi
fi

disk_image="$image"
if [[ "$image" == *.qcow2.zst ]]; then
  disk_image="${image%.zst}"
  if (( dry_run )); then
    printf '[dry-run] zstd -d --keep %q -o %q\n' "$image" "$disk_image"
  elif [[ ! -f "$disk_image" ]]; then
    command -v zstd >/dev/null 2>&1 || die "zstd is required to decompress $image"
    zstd -d --keep "$image" -o "$disk_image"
  fi
fi

runtime_dir=""
if (( ! dry_run )); then
  runtime_dir=$(mktemp -d -t hornero-try-XXXXXX)
  cleanup() {
    rm -rf "$runtime_dir"
  }
  trap cleanup EXIT
else
  runtime_dir="/tmp/hornero-try-dryrun"
fi

boot_disk="$disk_image"
if (( ephemeral )); then
  abs_disk_image="$disk_image"
  if [[ "$abs_disk_image" != /* ]]; then
    abs_disk_image="$(cd -- "$(dirname -- "$disk_image")" 2>/dev/null && pwd)/$(basename -- "$disk_image")"
  fi
  boot_disk="$runtime_dir/ephemeral.qcow2"
  if (( dry_run )); then
    printf '[dry-run] qemu-img create -q -f qcow2 -F qcow2 -b %q %q\n' "$abs_disk_image" "$boot_disk"
  else
    command -v qemu-img >/dev/null 2>&1 || die "qemu-img is required for --ephemeral"
    qemu-img create -q -f qcow2 -F qcow2 -b "$abs_disk_image" "$boot_disk"
  fi
fi

resolved_gpu="$gpu"
if [[ "$resolved_gpu" == "auto" ]]; then
  if [[ "$(uname -s)" == "Linux" && -r /dev/kvm ]] && compgen -G "/dev/dri/renderD*" >/dev/null 2>&1; then
    resolved_gpu="virgl"
  else
    resolved_gpu="virtio"
  fi
fi

cmd=(qemu-system-x86_64 -name "try-horneroos" -machine q35 -smp "$cpus" -m "$ram_mb")
if [[ "$(uname -s)" == "Darwin" ]]; then
  cmd+=(-accel hvf -cpu host)
elif [[ -r /dev/kvm && -w /dev/kvm ]]; then
  cmd+=(-enable-kvm -cpu host)
else
  cmd+=(-cpu max)
fi

ovmf_code="${HORNERO_OVMF_CODE:-}"
ovmf_vars="${HORNERO_OVMF_VARS:-}"
if [[ -z "$ovmf_code" || -z "$ovmf_vars" ]]; then
  for pair in \
    "/usr/share/OVMF/x64/OVMF_CODE.4m.fd:/usr/share/OVMF/x64/OVMF_VARS.4m.fd" \
    "/usr/share/edk2/x64/OVMF_CODE.4m.fd:/usr/share/edk2/x64/OVMF_VARS.4m.fd" \
    "/usr/share/OVMF/OVMF_CODE_4M.fd:/usr/share/OVMF/OVMF_VARS_4M.fd" \
    "/usr/share/OVMF/OVMF_CODE.fd:/usr/share/OVMF/OVMF_VARS.fd" \
    "/usr/share/edk2/ovmf/OVMF_CODE.fd:/usr/share/edk2/ovmf/OVMF_VARS.fd" \
    "/usr/share/qemu/ovmf-x86_64-code.bin:/usr/share/qemu/ovmf-x86_64-vars.bin"
  do
    cand_code="${pair%%:*}"
    cand_vars="${pair#*:}"
    if [[ -f "$cand_code" && -f "$cand_vars" ]]; then
      ovmf_code="$cand_code"
      ovmf_vars="$cand_vars"
      break
    fi
  done
  : "${ovmf_code:=/usr/share/OVMF/x64/OVMF_CODE.4m.fd}"
  : "${ovmf_vars:=/usr/share/OVMF/x64/OVMF_VARS.4m.fd}"
fi
if [[ -f "$ovmf_code" && -f "$ovmf_vars" ]]; then
  local_vars="$runtime_dir/OVMF_VARS.4m.fd"
  if (( ! dry_run )); then
    cp "$ovmf_vars" "$local_vars"
  fi
  cmd+=(
    -drive "if=pflash,format=raw,readonly=on,file=$ovmf_code"
    -drive "if=pflash,format=raw,file=$local_vars"
  )
else
  printf 'warning: OVMF UEFI firmware not found (install edk2-ovmf / ovmf); UEFI-only HorneroOS images may not boot\n' >&2
fi

case "$resolved_gpu" in
  virgl)
    cmd+=(-device "virtio-vga-gl,xres=1280,yres=800" -display "gtk,gl=on")
    ;;
  virtio)
    cmd+=(-device "virtio-vga,xres=1280,yres=800")
    ;;
  software)
    cmd+=(-vga std)
    ;;
esac

cmd+=(
  -drive "file=${boot_disk},format=qcow2,if=virtio"
  -netdev "user,id=net0"
  -device "virtio-net-pci,netdev=net0"
  -device qemu-xhci
  -device usb-tablet
  -device usb-kbd
)

if (( dry_run )); then
  printf 'Resolved GPU mode: %s\n' "$resolved_gpu"
  printf 'Command:'
  printf ' %q' "${cmd[@]}"
  printf '\n'
  exit 0
fi

command -v qemu-system-x86_64 >/dev/null 2>&1 || die "qemu-system-x86_64 is not installed"
"${cmd[@]}"
