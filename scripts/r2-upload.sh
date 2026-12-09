#!/usr/bin/env bash
# Gated Cloudflare R2 upload hook for HorneroOS release artifacts (#125).
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: r2-upload.sh --file PATH --key OBJECT_KEY [OPTIONS]

Upload a verified release artifact (.iso, .qcow2.zst, .sha256, .asc, .manifest.json)
to Cloudflare R2 and report the branded CDN URL.

Options:
  --file PATH             Local file to upload
  --key OBJECT_KEY        Destination object key inside the R2 bucket (e.g. iso/0.3.0/file.iso)
  --cdn-base-url URL      Public CDN base URL (default: $HORNERO_CDN_BASE_URL or https://releases.horneroos.com)
  --content-type MIME     Optional Content-Type header override
  --dry-run               Validate inputs and print upload plan without credentials or network access
  -h, --help              Show this help message
EOF
}

file=""
key=""
cdn_base_url="${HORNERO_CDN_BASE_URL:-https://releases.horneroos.com}"
content_type=""
dry_run=0

while (($#)); do
  case "$1" in
    --file)
      file="${2:?--file requires a path}"
      shift 2
      ;;
    --key)
      key="${2:?--key requires an object key}"
      shift 2
      ;;
    --cdn-base-url)
      cdn_base_url="${2:?--cdn-base-url requires a URL}"
      shift 2
      ;;
    --content-type)
      content_type="${2:?--content-type requires a MIME type}"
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
      printf 'r2-upload: unknown option: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

[[ -n "$file" && -n "$key" ]] || { usage >&2; exit 2; }
[[ -f "$file" ]] || { printf 'r2-upload: file not found: %s\n' "$file" >&2; exit 1; }

if [[ "$key" == /* || "$key" == *..* || ! "$key" =~ ^[A-Za-z0-9._/-]+$ ]]; then
  printf 'r2-upload: invalid object key: %s\n' "$key" >&2
  exit 2
fi

cdn_base_url="${cdn_base_url%/}"
if [[ ! "$cdn_base_url" =~ ^https://[^/]+ ]]; then
  printf 'r2-upload: invalid --cdn-base-url (must be https://...): %s\n' "$cdn_base_url" >&2
  exit 2
fi

bucket="${R2_BUCKET:-}"
endpoint="${R2_ENDPOINT:-}"

if (( dry_run )); then
  bucket="${bucket:-horneroos-releases}"
  endpoint="${endpoint:-https://<account-id>.r2.cloudflarestorage.com}"
  printf '{"dryRun": true, "file": "%s", "destination": "s3://%s/%s", "endpoint": "%s", "cdnUrl": "%s/%s"}\n' \
    "$file" "$bucket" "$key" "$endpoint" "$cdn_base_url" "$key"
  exit 0
fi

for var_name in R2_ENDPOINT R2_BUCKET R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY; do
  if [[ -z "${!var_name:-}" ]]; then
    printf 'r2-upload: missing required R2 credential/config environment variable: %s\n' "$var_name" >&2
    exit 1
  fi
done

command -v aws >/dev/null 2>&1 || {
  printf 'r2-upload: aws CLI is required for real R2 uploads\n' >&2
  exit 1
}

aws_args=(
  s3 cp "$file" "s3://$R2_BUCKET/$key"
  --endpoint-url "$R2_ENDPOINT"
  --only-show-errors
)
if [[ -n "$content_type" ]]; then
  aws_args+=(--content-type "$content_type")
fi

AWS_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID" \
AWS_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY" \
AWS_DEFAULT_REGION="auto" \
  aws "${aws_args[@]}"

printf 'Uploaded %s -> %s/%s\n' "$file" "$cdn_base_url" "$key"
