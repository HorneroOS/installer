"""Tests for automated ISO/QCOW2 release CI, R2 upload hook, and Try HorneroOS launcher (#125, #126)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RELEASE_ARTIFACTS = ROOT / "scripts/release-artifacts.py"
R2_UPLOAD = ROOT / "scripts/r2-upload.sh"
TRY_HORNEROOS = ROOT / "scripts/try-horneroos.sh"
BUILD_ISO = ROOT / "scripts/build-iso.sh"
TRY_METADATA = ROOT / "image/vm/try-horneroos.json"
BUILD_ISO_WORKFLOW = ROOT / ".github/workflows/build-iso.yml"


def _load_release_artifacts():
    spec = importlib.util.spec_from_file_location("release_artifacts", RELEASE_ARTIFACTS)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_iso_exports_source_date_epoch() -> None:
    text = BUILD_ISO.read_text(encoding="utf-8")
    assert "SOURCE_DATE_EPOCH" in text
    assert "git -C \"$ROOT\" log -1 --format=%ct HEAD" in text


def test_release_cdn_url_parameterization_and_validation() -> None:
    mod = _load_release_artifacts()
    urls = mod.build_cdn_urls(
        kind="iso",
        version="0.3.0",
        artifact="horneroos-0.3.0-x86_64.iso",
    )
    assert urls["cdnBaseUrl"] == "https://releases.horneroos.com"
    assert urls["urls"]["artifact"] == "https://releases.horneroos.com/iso/0.3.0/horneroos-0.3.0-x86_64.iso"
    assert urls["urls"]["signature"] == "https://releases.horneroos.com/iso/0.3.0/horneroos-0.3.0-x86_64.iso.asc"

    custom = mod.build_cdn_urls(
        kind="vm",
        version="0.3.0",
        artifact="horneroos-0.3.0-desktop-qemu-x86_64.qcow2.zst",
        cdn_base_url="https://mirror.example.org/hornero/",
    )
    assert custom["cdnBaseUrl"] == "https://mirror.example.org/hornero"
    assert custom["objectKeys"]["manifest"] == "vm/0.3.0/horneroos-0.3.0-desktop-qemu-x86_64.qcow2.zst.manifest.json"

    with pytest.raises(ValueError, match="Invalid CDN base URL"):
        mod.build_cdn_urls(kind="iso", version="0.3.0", artifact="a.iso", cdn_base_url="http://insecure.example")

    with pytest.raises(ValueError, match="Invalid artifact filename"):
        mod.build_cdn_urls(kind="iso", version="0.3.0", artifact="../escape.iso")


def test_verify_artifact_checksum_manifest_and_tamper_detection(tmp_path: Path) -> None:
    mod = _load_release_artifacts()
    artifact = tmp_path / "horneroos-0.3.0-desktop-qemu-x86_64.qcow2.zst"
    artifact.write_bytes(b"hornero-qcow2-payload")
    digest = hashlib.sha256(b"hornero-qcow2-payload").hexdigest()

    sha_file = tmp_path / f"{artifact.name}.sha256"
    sha_file.write_text(f"{digest}  {artifact.name}\n", encoding="utf-8")

    manifest_file = tmp_path / f"{artifact.name}.manifest.json"
    manifest_file.write_text(
        json.dumps({"artifact": artifact.name, "artifact_sha256": digest}),
        encoding="utf-8",
    )

    res = mod.verify_artifact(artifact, sha256_path=sha_file, manifest_path=manifest_file)
    assert res["checksumVerified"] is True
    assert res["manifestVerified"] is True
    assert res["sha256"] == digest

    sha_file.write_text(("0" * 64) + f"  {artifact.name}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        mod.verify_artifact(artifact, sha256_path=sha_file)


def test_verify_artifact_gpg_detached_signature(tmp_path: Path) -> None:
    if not shutil.which("gpg"):
        pytest.skip("gpg not installed")
    mod = _load_release_artifacts()

    gnupg_home = tmp_path / "gnupg-src"
    gnupg_home.mkdir(mode=0o700)
    env = {**os.environ, "GNUPGHOME": str(gnupg_home)}

    batch_params = (
        "%echo Generating test key\n"
        "Key-Type: eddsa\n"
        "Key-Curve: ed25519\n"
        "Name-Real: Hornero Test Signer\n"
        "Name-Email: test@horneroos.com\n"
        "Expire-Date: 0\n"
        "%no-protection\n"
        "%commit\n"
    )
    gen = subprocess.run(
        ["gpg", "--batch", "--gen-key"],
        input=batch_params,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    if gen.returncode != 0:
        pytest.skip(f"gpg keygen unavailable in environment: {gen.stderr}")

    pubkey = tmp_path / "release.pub"
    subprocess.run(
        ["gpg", "--batch", "--armor", "--export", "test@horneroos.com"],
        env=env,
        stdout=pubkey.open("wb"),
        check=True,
    )

    artifact = tmp_path / "horneroos-0.3.0-x86_64.iso"
    artifact.write_bytes(b"hornero-iso-payload")
    sig = tmp_path / f"{artifact.name}.asc"
    subprocess.run(
        ["gpg", "--batch", "--yes", "--armor", "--detach-sign", "--output", str(sig), str(artifact)],
        env=env,
        check=True,
    )

    res = mod.verify_artifact(artifact, signature_path=sig, pubkey_path=pubkey)
    assert res["gpgVerified"] is True

    artifact.write_bytes(b"tampered-iso-payload")
    with pytest.raises(ValueError, match="GPG signature verification failed"):
        mod.verify_artifact(artifact, signature_path=sig, pubkey_path=pubkey)


def test_r2_upload_hook_dry_run_and_secret_gate(tmp_path: Path) -> None:
    sample = tmp_path / "sample.iso.sha256"
    sample.write_text("abc  sample.iso\n", encoding="utf-8")

    dry = subprocess.run(
        [
            str(R2_UPLOAD),
            "--file",
            str(sample),
            "--key",
            "iso/0.3.0/sample.iso.sha256",
            "--dry-run",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert dry.returncode == 0, dry.stderr
    plan = json.loads(dry.stdout)
    assert plan["dryRun"] is True
    assert plan["cdnUrl"] == "https://releases.horneroos.com/iso/0.3.0/sample.iso.sha256"

    clean_env = {k: v for k, v in os.environ.items() if not k.startswith("R2_")}
    gated = subprocess.run(
        [
            str(R2_UPLOAD),
            "--file",
            str(sample),
            "--key",
            "iso/0.3.0/sample.iso.sha256",
        ],
        env=clean_env,
        check=False,
        capture_output=True,
        text=True,
    )
    assert gated.returncode == 1
    assert "missing required R2 credential" in gated.stderr


def test_try_horneroos_dry_run_and_metadata(tmp_path: Path) -> None:
    meta = json.loads(TRY_METADATA.read_text(encoding="utf-8"))
    assert meta["schema"] == "hornero.try.appliance/1"
    assert meta["cdnBaseUrl"] == "https://releases.horneroos.com"
    assert meta["recommendedVm"]["ramMiB"] >= 4096

    cdn_dry = subprocess.run(
        [str(TRY_HORNEROOS), "--version", "0.3.0", "--edition", "desktop", "--dry-run"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert cdn_dry.returncode == 0, cdn_dry.stderr
    cdn_plan = json.loads(cdn_dry.stdout)
    assert cdn_plan["artifact"] == "horneroos-0.3.0-desktop-qemu-x86_64.qcow2.zst"
    assert cdn_plan["download"]["artifact"].startswith("https://releases.horneroos.com/vm/0.3.0/")

    fake_img = tmp_path / "horneroos-0.3.0-desktop-qemu-x86_64.qcow2.zst"
    fake_img.write_bytes(b"zst-bytes")
    local_dry = subprocess.run(
        [str(TRY_HORNEROOS), "--image", str(fake_img), "--ephemeral", "--dry-run"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert local_dry.returncode == 0, local_dry.stderr
    assert "zstd -d --keep" in local_dry.stdout
    assert "qemu-img create" in local_dry.stdout
    assert "qemu-system-x86_64" in local_dry.stdout


def test_release_workflow_and_shell_scripts_syntax() -> None:
    workflow = yaml.safe_load(BUILD_ISO_WORKFLOW.read_text(encoding="utf-8"))
    assert workflow["name"] == "build-iso"
    assert "workflow_dispatch" in workflow["on"]
    assert set(workflow["jobs"]) == {"preflight-and-plan", "build-and-publish-iso", "build-and-publish-vm"}
    assert workflow["jobs"]["preflight-and-plan"]["runs-on"] == "ubuntu-latest"

    wf_text = BUILD_ISO_WORKFLOW.read_text(encoding="utf-8")
    assert "R2_ENDPOINT" in wf_text and "HORNERO_RELEASE_GPG_PRIVATE_KEY" in wf_text
    assert "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683" in wf_text

    for script in (R2_UPLOAD, TRY_HORNEROOS, BUILD_ISO):
        assert os.access(script, os.X_OK), f"{script} must be executable"
        res = subprocess.run(["bash", "-n", str(script)], check=False, capture_output=True, text=True)
        assert res.returncode == 0, res.stderr

    shellcheck = shutil.which("shellcheck")
    if shellcheck:
        for script in (R2_UPLOAD, TRY_HORNEROOS):
            lint = subprocess.run([shellcheck, str(script)], check=False, capture_output=True, text=True)
            assert lint.returncode == 0, f"shellcheck failed on {script}:\n{lint.stdout}\n{lint.stderr}"
