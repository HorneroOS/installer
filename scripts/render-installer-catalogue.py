#!/usr/bin/env python3
"""Render Calamares edition choices from the pinned Hornero product model."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import urllib.request
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
LOCK_PATH = ROOT / "installer.lock.yaml"
OUTPUT = ROOT / "image" / "calamares" / "modules" / "packagechooser.conf"
ALLOWED_MATURITIES = {"preview", "supported", "experimental"}
CHOICE_SCREENSHOTS = {
    "desktop-hyprland": "screenshots/desktop-hyprland.jpg",
    "desktop-niri": "screenshots/desktop-niri.svg",
}


def verify_product_source(root: Path, lock: dict) -> None:
    expected = lock["product"]
    for field, relative in (
        ("catalogueSha256", "editions/catalogue.yaml"),
        ("resolverSha256", "scripts/resolve-edition.py"),
    ):
        digest = hashlib.sha256((root / relative).read_bytes()).hexdigest()
        if digest != expected[field]:
            raise ValueError(
                f"product source {relative} does not match the locked Hornero revision "
                f"{expected['revision']}"
            )


def prepare_private_cache(path: Path) -> Path:
    """Create or validate a user-owned, private product-source cache."""
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    metadata = path.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_uid != os.getuid():
        raise ValueError(f"cache directory must be a user-owned directory: {path}")
    if stat.S_IMODE(metadata.st_mode) & 0o077:
        raise ValueError(f"cache directory must not be accessible by other users: {path}")
    parent = path.parent.stat()
    if stat.S_IMODE(parent.st_mode) & 0o022 and not stat.S_IMODE(parent.st_mode) & stat.S_ISVTX:
        raise ValueError(f"cache parent must not be writable by other users: {path.parent}")
    return path


def load_product_root(
    lock: dict,
    source: Path | None,
    cache_dir: Path,
    *,
    allow_unpinned_source: bool = False,
) -> Path:
    if source:
        root = source.resolve()
        if not allow_unpinned_source:
            verify_product_source(root, lock)
        return root
    url = lock["product"]["repository"].removesuffix(".git")
    revision = lock["product"]["revision"]
    archive_url = f"{url}/archive/{revision}.tar.gz"
    private_cache = prepare_private_cache(cache_dir)
    cache = private_cache / "product" / revision
    if cache.is_symlink():
        raise ValueError(f"cached product source must not be a symlink: {cache}")
    if cache.exists():
        verify_product_source(cache, lock)
        return cache
    cache.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(prefix="hornero-installer-product-") as temp:
        archive = Path(temp) / "hornero.tar.gz"
        urllib.request.urlretrieve(archive_url, archive)
        unpacked = Path(temp) / "source"
        unpacked.mkdir()
        subprocess.run(["tar", "-xzf", str(archive), "-C", str(unpacked), "--strip-components=1"], check=True)
        verify_product_source(unpacked, lock)
        shutil.copytree(unpacked, cache)
        return cache


def resolve(root: Path, edition: str, compositor: str | None) -> dict:
    command = ["python3", str(root / "scripts" / "resolve-edition.py"), edition, "--json"]
    if compositor:
        command += ["--compositor", compositor]
    return json.loads(subprocess.check_output(command, text=True))


def resolve_studio_selection(root: Path, specialization: str) -> dict:
    command = ["python3", str(root / "scripts" / "resolve-edition.py"), "studio",
               "--specialization", specialization]
    return json.loads(subprocess.check_output(command, text=True))


def resolve_gaming_selection(root: Path, specialization: str) -> dict:
    command = ["python3", str(root / "scripts" / "resolve-edition.py"), "gaming",
               "--specialization", specialization]
    return json.loads(subprocess.check_output(command, text=True))


def resolve_recovery_selection(root: Path) -> dict:
    command = ["python3", str(root / "scripts" / "resolve-edition.py"), "desktop",
               "--compositor", "hyprland", "--installation",
               "--capability", "snapshots"]
    return json.loads(subprocess.check_output(command, text=True))


def recovery_candidate_choices(root: Path, catalogue: dict, desktop_choice: dict) -> list[dict]:
    """Recovery choice for a candidate/testing ISO build.

    Desktop (Hyprland) plus the opt-in `snapshots` capability
    (snapper, snap-pac, grub-btrfs), resolved through the canonical
    installation resolver - never an installer-owned package list.
    The choice exists so the disposable-VM restore proof in
    docs/SNAPSHOT_BACKEND_CONTRACT.md (HorneroOS/hornero#179) can
    run against a real candidate install. It must never reach a
    release render, and its copy must never claim proven rollback:
    until that VM proof passes, HorneroOS reports no OS snapshot
    backend. Meaningful only on a Btrfs target with the top-level
    /.snapshots store; the installer factory step stays a no-op
    otherwise.
    """
    plan = resolve_recovery_selection(root)
    desktop_packages = [pkg for pkg in desktop_choice["packages"] if pkg != desktop_choice["profilePackage"]]
    packages = list(desktop_packages)
    for package in plan["packages"]:
        if package not in packages:
            packages.append(package)
    profile_package = "hornero-profile-desktop-hyprland-recovery"
    profile = dict(desktop_choice["profile"])
    profile["recoverySelection"] = {
        "capabilities": ["snapshots"],
        "services": plan.get("services", []),
        "selection": plan.get("selection", {}),
    }
    return [{
        "id": "desktop-hyprland-recovery",
        "name": "HorneroOS Desktop — Recovery candidate (Btrfs snapshots)",
        "description": (
            "Desktop based on HorneroOS Desktop with the opt-in Btrfs snapshot "
            "stack (snapper) for recovery testing. Candidate testing only — not "
            "part of the default release. Requires a Btrfs target; "
            "system rollback is not proven yet and is not claimed by choosing "
            "this profile."
        ),
        "packages": [*packages, profile_package],
        "profilePackage": profile_package,
        "profile": profile,
        "edition": "desktop",
        "compositor": "hyprland",
        "maturity": desktop_choice["maturity"],
        "compositorMaturity": desktop_choice["compositorMaturity"],
        "isDefault": False,
        "candidate": True,
        "capabilities": ["snapshots"],
    }]


def gaming_candidate_choices(root: Path, catalogue: dict, desktop_packages: list[str]) -> list[dict]:
    """Gaming specialization choices for a candidate/testing ISO build.

    The Gaming edition itself is `supported` in the canonical catalogue
    and is offered by the default render; these specialization items only
    exist when the builder explicitly opts into a candidate build. Each
    specialization resolves through the canonical resolver: Steam is
    proprietary and never installed by group selection (recorded as a
    post-install opt-in), reference-only applications cannot appear, and
    no GPU driver is chosen here (hardware decision at install/first
    boot, never from a PCI ID). Packages = Desktop (Hyprland) + Gaming
    platform + the specialization's own applications.
    """
    resolved_gaming = resolve(root, "gaming", "hyprland")
    result = []
    for spec_id, spec in catalogue["gamingSpecializations"].items():
        selection = resolve_gaming_selection(root, spec_id)
        packages = list(desktop_packages)
        for package in selection["packages"]:
            if package not in packages:
                packages.append(package)
        profile_package = f"hornero-profile-gaming-hyprland-{spec_id}"
        profile = dict(resolved_gaming)
        profile["gamingSelection"] = selection
        opt_ins = selection["proprietaryOptInRequired"]
        description = (
            f"Gaming desktop based on HorneroOS Desktop. Profile: {spec['title']}. "
            "Candidate specialization — testing only, not part of the default release. "
            "No hardware is qualified by choosing this profile."
        )
        if opt_ins:
            titles = [catalogue["gamingApplications"][app]["title"] for app in opt_ins]
            description += (
                " Not installed by this selection (explicit post-install opt-in required): "
                + ", ".join(titles) + "."
            )
        result.append({
            "id": f"gaming-hyprland-{spec_id}",
            "name": f"HorneroOS Gaming — {spec['title']} (Candidate)",
            "description": description,
            "packages": [*packages, profile_package],
            "profilePackage": profile_package,
            "profile": profile,
            "edition": "gaming",
            "compositor": "hyprland",
            "maturity": catalogue["editions"]["gaming"]["maturity"],
            "compositorMaturity": catalogue["compositors"]["hyprland"]["maturity"],
            "isDefault": False,
            "candidate": True,
            "specializations": [spec_id],
        })
    return result


def studio_candidate_choices(root: Path, catalogue: dict, desktop_packages: list[str]) -> list[dict]:
    """Studio choices for a candidate/testing ISO build.

    Studio is a `supported` edition in the canonical catalogue; these
    candidate-only specialization items only exist when the builder
    explicitly opts into a candidate build. Each
    specialization resolves through the canonical resolver: proprietary
    applications are never installed by group selection (they are
    recorded as post-install opt-ins), and reference-only applications
    cannot appear. Packages = Desktop (Hyprland) + Studio platform +
    the specialization's own applications.
    """
    resolved_studio = resolve(root, "studio", "hyprland")
    result = []
    for spec_id, spec in catalogue["studioSpecializations"].items():
        selection = resolve_studio_selection(root, spec_id)
        packages = list(desktop_packages)
        for package in selection["packages"]:
            if package not in packages:
                packages.append(package)
        profile_package = f"hornero-profile-studio-hyprland-{spec_id}"
        profile = dict(resolved_studio)
        profile["studioSelection"] = selection
        opt_ins = selection["proprietaryOptInRequired"]
        manual_opt_ins = selection.get("manualOptInRequired", [])
        description = (
            f"Creative workstation based on HorneroOS Desktop. Specialization: {spec['title']}. "
            "Candidate specialization — testing only, not part of the default release."
        )
        if opt_ins:
            titles = [catalogue["studioApplications"][app]["title"] for app in opt_ins]
            description += (
                " Not installed by this selection (explicit post-install opt-in required): "
                + ", ".join(titles) + "."
            )
        if manual_opt_ins:
            titles = [catalogue["studioApplications"][app]["title"] for app in manual_opt_ins]
            description += (
                " Not installed by this selection (explicit manual post-install opt-in only, "
                "never downloaded by the installer): " + ", ".join(titles) + "."
            )
        result.append({
            "id": f"studio-hyprland-{spec_id}",
            "name": f"HorneroOS Studio — {spec['title']} (Candidate)",
            "description": description,
            "packages": [*packages, profile_package],
            "profilePackage": profile_package,
            "profile": profile,
            "edition": "studio",
            "compositor": "hyprland",
            "maturity": catalogue["editions"]["studio"]["maturity"],
            "compositorMaturity": catalogue["compositors"]["hyprland"]["maturity"],
            "isDefault": False,
            "candidate": True,
            "specializations": [spec_id],
        })
    return result


def choices(root: Path, candidate_studio: bool = False, candidate_gaming: bool = False, candidate_recovery: bool = False) -> list[dict]:
    catalogue = yaml.safe_load((root / "editions" / "catalogue.yaml").read_text(encoding="utf-8"))
    result = []
    for edition_id, edition in catalogue["editions"].items():
        maturity = edition["maturity"]
        if maturity not in ALLOWED_MATURITIES:
            continue
        compositor = edition.get("compositor")
        while isinstance(compositor, dict) and "inherit" in compositor:
            compositor = catalogue["editions"][compositor["inherit"]].get("compositor")
        backends = compositor["supported"] if compositor else [None]
        for backend in backends:
            backend_maturity = catalogue["compositors"][backend]["maturity"] if backend else None
            if backend_maturity == "planned":
                continue
            resolved = resolve(root, edition_id, backend)
            if resolved["maturity"] not in ALLOWED_MATURITIES:
                continue
            if backend and backend_maturity == "experimental":
                label = f"{edition['title']} — {backend.title()} (Experimental)"
            elif backend:
                label = f"{edition['title']} — {backend.title()}"
            else:
                label = edition["title"]
            profile_package = f"hornero-profile-{edition_id}-{backend}" if backend else f"hornero-profile-{edition_id}"
            option = {
                "id": f"{edition_id}-{backend}" if backend else edition_id,
                "name": label,
                "description": description(edition_id, backend, maturity, backend_maturity),
                "packages": [*resolved["packages"], profile_package],
                "profilePackage": profile_package,
                "profile": resolved,
                "edition": edition_id,
                "compositor": backend,
                "maturity": maturity,
                "compositorMaturity": backend_maturity,
                "isDefault": bool(edition_id == "desktop" and compositor and backend == compositor.get("default")),
            }
            if edition.get("defaultPerformanceProfile"):
                option["defaultPerformanceProfile"] = edition["defaultPerformanceProfile"]
            if edition.get("recommendedPerformanceProfiles"):
                option["recommendedPerformanceProfiles"] = list(edition["recommendedPerformanceProfiles"])
            result.append(option)
    if candidate_studio or candidate_gaming or candidate_recovery:
        desktop = next((c for c in result if c["id"] == "desktop-hyprland"), None)
        if desktop is None:
            raise ValueError("candidate choices require the desktop-hyprland composition")
        desktop_packages = [pkg for pkg in desktop["packages"] if pkg != desktop["profilePackage"]]
    if candidate_studio:
        result.extend(studio_candidate_choices(root, catalogue, desktop_packages))
    if candidate_gaming:
        result.extend(gaming_candidate_choices(root, catalogue, desktop_packages))
    if candidate_recovery:
        result.extend(recovery_candidate_choices(root, catalogue, desktop))
    if not result:
        raise ValueError("the pinned product catalogue exposes no installable compositions")
    return result


def render_profile_package(output: Path, choice: dict, revision: str) -> None:
    """Create a small local package that records the selected installation profile."""
    if output.is_symlink():
        raise ValueError(f"profile package output cannot be a symlink: {output}")
    if output.exists() and not output.is_dir():
        raise ValueError(f"profile package output must be a directory: {output}")
    package_name = choice["profilePackage"]
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", package_name):
        raise ValueError(f"invalid generated profile package name: {package_name!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("profile source revision must be a full lowercase Git SHA")
    package_version = f"0.0.0.{revision}"
    directory = output / package_name
    directory.mkdir(parents=True, exist_ok=True)
    profile = {
        "apiVersion": "hornero.os/v1",
        "kind": "InstalledProfile",
        "sourceRevision": revision,
        "profilePackage": package_name,
        "edition": choice["profile"],
    }
    (directory / "system-profile.json").write_text(
        json.dumps(profile, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (directory / "PKGBUILD").write_text(
        "\n".join(
            [
                "# Generated from HorneroOS/hornero editions/catalogue.yaml; do not edit.",
                f"pkgname={package_name}",
                f"pkgver={package_version}",
                "pkgrel=1",
                f"pkgdesc='Installed HorneroOS profile metadata for {package_name}'",
                "arch=('any')",
                "license=('CC0-1.0')",
                "source=('system-profile.json')",
                "sha256sums=('SKIP')",
                "package() {",
                "  install -Dm644 \"$srcdir/system-profile.json\" \\",
                "    \"$pkgdir/usr/lib/hornero/system-profile.json\"",
                "}",
                "",
            ]
        ),
        encoding="utf-8",
    )


def description(edition: str, compositor: str | None, maturity: str, backend_maturity: str | None) -> str:
    if edition == "server":
        summary = "Headless system for homelabs and services. It starts without a graphical session."
    elif edition == "desktop":
        summary = "Wayland-first desktop with Hornero Shell, themes, layouts and Control Center."
    elif edition == "studio":
        summary = "Creative workstation based on HorneroOS Desktop."
    elif edition == "gaming":
        summary = "Gaming desktop based on HorneroOS Desktop, with Gamescope, GameMode and MangoHud; launchers are explicit opt-ins."
    else:
        summary = "Server-derived host for isolated autonomous-agent workloads."
    if compositor:
        summary += f" Compositor: {compositor.title()}."
    marks = []
    if maturity == "preview":
        marks.append("Preview");
    if backend_maturity == "experimental":
        marks.append("Experimental compositor")
    if marks:
        summary += " " + ", ".join(marks) + " support."
    return summary


def composable_catalogue(catalogue: dict) -> dict | None:
    """Catalogue kernel/bootloader/capability/performance maps, or None if absent.

    The pinned catalogue is the only source. When it does not yet ship
    these maps the composable choosers are not rendered and the current
    single-chooser flow stays byte-identical — nothing is invented here.
    """
    kernels = catalogue.get("kernels")
    bootloaders = catalogue.get("bootloaders")
    if not kernels or not bootloaders:
        return None
    return {
        "kernelProviders": catalogue.get("kernelProviders") or {},
        "kernels": kernels,
        "performanceProfiles": catalogue.get("performanceProfiles") or {},
        "bootloaders": bootloaders,
        "capabilities": catalogue.get("capabilities") or {},
    }


def render_composable_choosers(output_dir: Path, catalogue: dict) -> list[str]:
    """Render kernel/bootloader/capability/performance choosers from catalogue maps."""
    import sys as _sys

    _sys.path.insert(0, str(Path(__file__).resolve().parent))
    import installation_plan as plan_module

    maps = composable_catalogue(catalogue)
    if maps is None:
        return []
    written: list[str] = []
    defaults = [k for k, v in maps["kernels"].items() if v.get("default")]
    if len(defaults) > 1:
        raise ValueError(f"catalogue must have at most one default kernel; found {defaults}")
    kernel_items = []
    for kernel_id, entry in maps["kernels"].items():
        provider = entry.get("provider", "arch-official")
        maturity = entry.get("maturity", "supported")
        flags = []
        if entry.get("schedExt"):
            flags.append("sched_ext")
        if entry.get("eacSigned"):
            flags.append("EAC-signed")
        notes = entry.get("notes") or f"Kernel {kernel_id}."
        meta = f"Provider: {provider}; maturity: {maturity}"
        if flags:
            meta += f"; features: {', '.join(flags)}"
        kernel_items.append(
            {
                "id": kernel_id,
                "name": kernel_id + (" (primary default)" if entry.get("default") else ""),
                "description": f"{notes} ({meta})",
                "provider": provider,
                "maturity": maturity,
                "eacSigned": bool(entry.get("eacSigned", False)),
                "schedExt": bool(entry.get("schedExt", False)),
                "packages": [
                    *entry.get("packages", []),
                    *([entry["headers"]] if entry.get("headers") else []),
                ],
            }
        )
    kernel_conf = {
        "mode": "requiredmultiple",
        "method": "packages",
        "default": defaults,
        "labels": {
            "step": "Kernels (Ctrl-click to select multiple; primary listed first)"
        },
        "items": kernel_items,
    }
    (output_dir / "packagechooser-kernel.conf").write_text(
        yaml.safe_dump(kernel_conf, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    written.append("packagechooser-kernel.conf")

    bootloader_defaults = [b for b, v in maps["bootloaders"].items() if v.get("default")]
    bootloader_conf = {
        "mode": "required",
        "method": "legacy",
        "default": bootloader_defaults[0] if bootloader_defaults else "grub",
        "labels": {"step": "Bootloader"},
        "items": [
            {
                "id": bootloader_id,
                "name": bootloader_id,
                "description": (
                    f"Bootloader {bootloader_id}. "
                    f"Firmware: {', '.join(entry.get('firmwares', []))}. "
                    f"ESP base: {entry.get('espBaseMiB')} MiB."
                ),
            }
            for bootloader_id, entry in maps["bootloaders"].items()
        ],
    }
    (output_dir / "packagechooser-bootloader.conf").write_text(
        yaml.safe_dump(bootloader_conf, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    written.append("packagechooser-bootloader.conf")

    if maps["capabilities"]:
        capability_items = []
        for capability_id, entry in maps["capabilities"].items():
            packages = plan_module.entry_packages(catalogue, entry)
            capability_items.append(
                {
                    "id": capability_id,
                    "name": capability_id,
                    "description": f"Capability {capability_id}.",
                    "packages": packages,
                }
            )
        capability_conf = {
            "mode": "optionalmultiple",
            "method": "packages",
            "default": [],
            "labels": {
                "step": "Capabilities (Ctrl-click to select multiple)"
            },
            "items": capability_items,
        }
        (output_dir / "packagechooser-capabilities.conf").write_text(
            yaml.safe_dump(capability_conf, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        written.append("packagechooser-capabilities.conf")

    if maps["performanceProfiles"]:
        perf_defaults = [
            pid for pid, entry in maps["performanceProfiles"].items() if entry.get("default")
        ]
        perf_items = []
        for pid, entry in maps["performanceProfiles"].items():
            sched = entry.get("scxScheduler") or "native EEVDF"
            power = entry.get("powerProfile", "balanced")
            slice_name = entry.get("systemdSlice", "user.slice")
            perf_items.append(
                {
                    "id": pid,
                    "name": entry.get("title", pid),
                    "description": (
                        f"Scheduler: {sched}; power: {power}; slice: {slice_name}."
                        + (" Requires linux-cachyos-eac + Secure Boot for EAC." if entry.get("requiresRebootForEac") else "")
                    ),
                }
            )
        perf_conf = {
            "mode": "required",
            "method": "legacy",
            "default": perf_defaults[0] if perf_defaults else "balanced",
            "labels": {"step": "Performance profile"},
            "items": perf_items,
        }
        (output_dir / "packagechooser-performance.conf").write_text(
            yaml.safe_dump(perf_conf, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        written.append("packagechooser-performance.conf")
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-source", type=Path, help="use a local Hornero checkout instead of the pinned source")
    parser.add_argument("--allow-unpinned-source", action="store_true", help="skip SHA verification when rendering from a local unreleased Hornero worktree")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--cache-dir", type=Path, default=Path.home() / ".cache" / "hornero-installer")
    parser.add_argument("--profile-packages-dir", type=Path, help="also render one profile metadata package per install choice")
    parser.add_argument("--candidate-studio", action="store_true", help="also render Studio specialization candidate choices for a candidate/testing ISO (never for a release build)")
    parser.add_argument("--candidate-gaming", action="store_true", help="also render Gaming specialization candidate choices for a candidate/testing ISO (never for a release build)")
    parser.add_argument("--candidate-recovery", action="store_true", help="also render the Desktop recovery candidate choice (opt-in snapshots capability) for a candidate/testing ISO (never for a release build)")
    parser.add_argument("--composable-choosers", action="store_true", help="also render kernel/bootloader/capability choosers from the catalogue maps (only once settings.conf wires them; default off so shipped modules stay inert-free)")
    args = parser.parse_args()
    if args.allow_unpinned_source and not args.product_source:
        parser.error("--allow-unpinned-source requires --product-source")
    lock = yaml.safe_load(LOCK_PATH.read_text(encoding="utf-8"))
    root = load_product_root(
        lock,
        args.product_source,
        args.cache_dir.expanduser().absolute(),
        allow_unpinned_source=args.allow_unpinned_source,
    )
    options = choices(root, candidate_studio=args.candidate_studio, candidate_gaming=args.candidate_gaming, candidate_recovery=args.candidate_recovery)
    if args.profile_packages_dir:
        output_dir = args.profile_packages_dir.expanduser().absolute()
        if output_dir.is_symlink():
            raise ValueError(f"profile package output cannot be a symlink: {output_dir}")
        if output_dir.exists() and not output_dir.is_dir():
            raise ValueError(f"profile package output must be a directory: {output_dir}")
        if output_dir.exists() and any(output_dir.iterdir()):
            raise ValueError(f"profile package output must be empty: {output_dir}")
        output_dir.mkdir(parents=True, exist_ok=True)
        for option in options:
            render_profile_package(output_dir, option, lock["product"]["revision"])
    defaults = [option["id"] for option in options if option["isDefault"]]
    if len(defaults) != 1:
        raise ValueError(f"the catalogue must resolve to one default compositor choice; found {defaults}")
    rendered = {
        "mode": "required",
        "method": "packages",
        "default": defaults[0],
        "labels": {"step": "Edition and compositor"},
        "items": [],
    }
    for choice in options:
        rendered["items"].append({
            "id": choice["id"],
            "name": choice["name"],
            "description": choice["description"],
            "packages": choice["packages"],
            "screenshot": CHOICE_SCREENSHOTS.get(choice["id"], ":/images/no-selection.png"),
        })
    args.output.parent.mkdir(parents=True, exist_ok=True)
    catalogue_doc = yaml.safe_load((root / "editions" / "catalogue.yaml").read_text(encoding="utf-8"))
    if args.composable_choosers:
        composable_files = render_composable_choosers(args.output.parent, catalogue_doc)
        if composable_files:
            print(f"rendered composable choosers: {', '.join(composable_files)}")
        else:
            print("pinned catalogue has no kernels/bootloaders maps; composable choosers not rendered")
    else:
        # Rendered chooser files without settings.conf wiring would be
        # inert in the ISO and fail check-installer; they are emitted
        # only by the wiring change that also delegates bootloader.conf.
        print("composable choosers not rendered (pass --composable-choosers with the settings wiring)")
    args.output.write_text(yaml.safe_dump(rendered, sort_keys=False, allow_unicode=True), encoding="utf-8")
    provenance = args.output.with_name("compositions.json")
    provenance.write_text(json.dumps({"productRevision": lock["product"]["revision"], "options": options}, indent=2) + "\n", encoding="utf-8")
    print(f"rendered {len(options)} install compositions from Hornero {lock['product']['revision']}")
    for option in options:
        print(f"  {option['id']}: {option['maturity']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
