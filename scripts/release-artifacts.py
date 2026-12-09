#!/usr/bin/env python3
"""Parameterize HorneroOS CDN URLs and verify release artifacts (#125, #126)."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_CDN_BASE_URL = "https://releases.horneroos.com"
HORNERO_RELEASE_GPG_FINGERPRINT = "FCFBEE43925AB5429362278AE59EAB44AA2498DC"
HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
SAFE_SEGMENT_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def normalize_cdn_base_url(raw: str | None, *, allow_http: bool = False) -> str:
    value = (raw or os.environ.get("HORNERO_CDN_BASE_URL") or DEFAULT_CDN_BASE_URL).strip()
    value = value.rstrip("/")
    parsed = urlparse(value)
    allowed_schemes = ("https", "http") if allow_http else ("https",)
    if parsed.scheme not in allowed_schemes or not parsed.netloc:
        raise ValueError(f"Invalid CDN base URL: {value!r}")
    return value


def build_cdn_urls(
    *,
    kind: str,
    version: str,
    artifact: str,
    cdn_base_url: str | None = None,
    allow_http: bool = False,
) -> dict:
    if kind not in {"iso", "vm"}:
        raise ValueError(f"Unsupported artifact kind: {kind!r} (expected 'iso' or 'vm')")
    if not SAFE_SEGMENT_RE.fullmatch(version):
        raise ValueError(f"Invalid version segment: {version!r}")
    if not SAFE_SEGMENT_RE.fullmatch(artifact):
        raise ValueError(f"Invalid artifact filename: {artifact!r}")

    base = normalize_cdn_base_url(cdn_base_url, allow_http=allow_http)
    prefix = f"{kind}/{version}"
    keys = {
        "artifact": f"{prefix}/{artifact}",
        "sha256": f"{prefix}/{artifact}.sha256",
        "signature": f"{prefix}/{artifact}.asc",
        "manifest": f"{prefix}/{artifact}.manifest.json",
    }
    return {
        "schema": "hornero.release.urls/1",
        "kind": kind,
        "version": version,
        "cdnBaseUrl": base,
        "prefix": prefix,
        "gpgKeyFingerprint": HORNERO_RELEASE_GPG_FINGERPRINT,
        "objectKeys": keys,
        "urls": {name: f"{base}/{key}" for name, key in keys.items()},
    }


def compute_sha256(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def parse_sha256_file(sha_path: Path, artifact_name: str) -> str:
    entries: list[tuple[str, str]] = []
    bare: list[str] = []
    for raw in sha_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        digest = parts[0]
        if not HEX64_RE.fullmatch(digest):
            raise ValueError(f"Invalid SHA-256 entry in {sha_path}: {line!r}")
        if len(parts) == 1:
            bare.append(digest.lower())
        else:
            name = parts[1].lstrip("*").strip()
            entries.append((digest.lower(), Path(name).name))

    for digest, base_name in entries:
        if base_name == artifact_name:
            return digest
    if entries:
        raise ValueError(f"No SHA-256 entry for {artifact_name!r} in {sha_path}")
    if len(bare) == 1:
        return bare[0]
    raise ValueError(f"No usable SHA-256 digest in {sha_path}")


def verify_gpg_signature(
    artifact: Path,
    signature: Path,
    *,
    pubkey: Path | None = None,
) -> dict:
    gpg = shutil.which("gpg")
    if not gpg:
        raise RuntimeError("gpg is required to verify detached signatures")
    if not signature.is_file():
        raise FileNotFoundError(f"Signature file not found: {signature}")

    with tempfile.TemporaryDirectory(prefix="hornero-gpg-verify-") as tmpdir:
        env = dict(os.environ)
        if pubkey is not None:
            if not pubkey.is_file():
                raise FileNotFoundError(f"Public key file not found: {pubkey}")
            gnupg_home = Path(tmpdir) / "gnupg"
            gnupg_home.mkdir(mode=0o700)
            env["GNUPGHOME"] = str(gnupg_home)
            imp = subprocess.run(
                [gpg, "--batch", "--quiet", "--import", str(pubkey)],
                env=env,
                check=False,
                capture_output=True,
                text=True,
            )
            if imp.returncode != 0:
                raise RuntimeError(f"Failed to import GPG public key: {imp.stderr.strip()}")

        res = subprocess.run(
            [gpg, "--batch", "--status-fd", "1", "--verify", str(signature), str(artifact)],
            env=env,
            check=False,
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise ValueError(
                f"GPG signature verification failed for {artifact.name}: {res.stderr.strip() or res.stdout.strip()}"
            )
        valid_sig = any("VALIDSIG" in line for line in res.stdout.splitlines())
        if not valid_sig:
            raise ValueError(f"GPG verification did not emit VALIDSIG for {artifact.name}")
        return {"verified": True, "signature": str(signature)}


def verify_artifact(
    artifact: Path,
    *,
    sha256_path: Path | None = None,
    manifest_path: Path | None = None,
    signature_path: Path | None = None,
    pubkey_path: Path | None = None,
) -> dict:
    if not artifact.is_file():
        raise FileNotFoundError(f"Artifact not found: {artifact}")
    actual_sha256 = compute_sha256(artifact)
    result: dict[str, object] = {
        "artifact": str(artifact),
        "sha256": actual_sha256,
        "bytes": artifact.stat().st_size,
    }

    if sha256_path is not None:
        if not sha256_path.is_file():
            raise FileNotFoundError(f"Checksum file not found: {sha256_path}")
        expected = parse_sha256_file(sha256_path, artifact.name)
        if actual_sha256 != expected:
            raise ValueError(
                f"SHA-256 mismatch for {artifact.name}: expected {expected}, got {actual_sha256}"
            )
        result["checksumVerified"] = True

    if manifest_path is not None:
        if not manifest_path.is_file():
            raise FileNotFoundError(f"Manifest file not found: {manifest_path}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest_sha = manifest.get("artifact_sha256") or manifest.get("sha256")
        if manifest_sha and str(manifest_sha).lower() != actual_sha256:
            raise ValueError(
                f"Manifest SHA-256 mismatch for {artifact.name}: expected {manifest_sha}, got {actual_sha256}"
            )
        manifest_artifact = manifest.get("artifact")
        if manifest_artifact and manifest_artifact != artifact.name:
            raise ValueError(
                f"Manifest artifact name mismatch: expected {manifest_artifact!r}, got {artifact.name!r}"
            )
        result["manifestVerified"] = True

    if signature_path is not None:
        gpg_res = verify_gpg_signature(artifact, signature_path, pubkey=pubkey_path)
        result["gpgVerified"] = gpg_res["verified"]

    return result


def build_appliance_metadata(
    *,
    version: str,
    edition: str = "desktop",
    compositor: str = "hyprland",
    arch: str = "x86_64",
    cdn_base_url: str | None = None,
    allow_http: bool = False,
) -> dict:
    if edition not in {"desktop", "studio", "gaming"}:
        raise ValueError(f"Invalid edition: {edition!r}")
    if compositor not in {"hyprland", "niri"}:
        raise ValueError(f"Invalid compositor: {compositor!r}")
    artifact = f"horneroos-{version}-{edition}-qemu-{arch}.qcow2.zst"
    cdn = build_cdn_urls(
        kind="vm",
        version=version,
        artifact=artifact,
        cdn_base_url=cdn_base_url,
        allow_http=allow_http,
    )
    return {
        "schema": "hornero.try.appliance/1",
        "version": version,
        "edition": edition,
        "compositor": compositor,
        "arch": arch,
        "artifact": artifact,
        "download": cdn["urls"],
        "gpgKeyFingerprint": HORNERO_RELEASE_GPG_FINGERPRINT,
        "guestCapabilities": [
            "virtio-gpu",
            "spice-vdagent-compatible",
            "qemu-guest-agent",
            "zram-zstd",
            "hornero-vm-gpu-detect",
        ],
        "recommendedVm": {
            "ramMiB": 4096,
            "cpus": 4,
            "firmware": "uefi",
            "diskFormat": "qcow2",
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_urls = sub.add_parser("urls", help="Emit canonical CDN URLs and R2 object keys")
    p_urls.add_argument("--kind", required=True, choices=["iso", "vm"])
    p_urls.add_argument("--version", required=True)
    p_urls.add_argument("--artifact", required=True)
    p_urls.add_argument("--cdn-base-url", default=None)
    p_urls.add_argument("--allow-http", action="store_true")

    p_verify = sub.add_parser("verify", help="Verify artifact SHA-256, manifest, and GPG signature")
    p_verify.add_argument("--artifact", type=Path, required=True)
    p_verify.add_argument("--sha256", type=Path, default=None)
    p_verify.add_argument("--manifest", type=Path, default=None)
    p_verify.add_argument("--signature", type=Path, default=None)
    p_verify.add_argument("--pubkey", type=Path, default=None)

    p_meta = sub.add_parser("appliance-metadata", help="Emit Try HorneroOS QCOW2 appliance metadata")
    p_meta.add_argument("--version", required=True)
    p_meta.add_argument("--edition", default="desktop")
    p_meta.add_argument("--compositor", default="hyprland")
    p_meta.add_argument("--arch", default="x86_64")
    p_meta.add_argument("--cdn-base-url", default=None)
    p_meta.add_argument("--allow-http", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.command == "urls":
            payload = build_cdn_urls(
                kind=args.kind,
                version=args.version,
                artifact=args.artifact,
                cdn_base_url=args.cdn_base_url,
                allow_http=args.allow_http,
            )
        elif args.command == "verify":
            payload = verify_artifact(
                args.artifact,
                sha256_path=args.sha256,
                manifest_path=args.manifest,
                signature_path=args.signature,
                pubkey_path=args.pubkey,
            )
        else:
            payload = build_appliance_metadata(
                version=args.version,
                edition=args.edition,
                compositor=args.compositor,
                arch=args.arch,
                cdn_base_url=args.cdn_base_url,
                allow_http=args.allow_http,
            )
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as error:
        print(f"release-artifacts: {error}", file=sys.stderr)
        return 1

    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
