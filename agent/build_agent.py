"""Build official Genesis Compute Agent release artifacts.

Usage:
    python agent/build_agent.py                 # build for the current OS
    python agent/build_agent.py --skip-installer
    python agent/build_agent.py --target linux  # on Linux with dpkg-deb available

The script reads agent/release.json, freezes the Python agent with PyInstaller,
creates the portable archive, and (on Windows) compiles the Inno Setup
installer. Every produced file is checked against the release manifest names.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parent
REPO_DIR = AGENT_DIR.parent
DIST_DIR = AGENT_DIR / "dist"
BUILD_DIR = AGENT_DIR / "build"
PACKAGING_DIR = AGENT_DIR / "packaging"
EXE_NAME = "GenesisComputeAgent"
PORTABLE_README = PACKAGING_DIR / "PORTABLE-README.txt"


def load_manifest() -> dict:
    manifest = json.loads((AGENT_DIR / "release.json").read_text(encoding="utf-8"))
    version = str(manifest["version"])
    init_text = (AGENT_DIR / "genesis_compute_agent" / "__init__.py").read_text(encoding="utf-8")
    marker = f'AGENT_VERSION = "{version}"'
    if marker not in init_text:
        raise SystemExit(
            f"Version mismatch: agent/release.json has {version}, but __init__.py does not contain {marker}."
        )
    return manifest


def asset_filename(manifest: dict, key: str) -> str:
    for asset in manifest.get("assets", []):
        if asset.get("key") == key:
            return str(asset["filename"]).replace("{version}", str(manifest["version"]))
    raise SystemExit(f"Release manifest has no asset with key {key!r}.")


def run(command: list[str], *, cwd: Path | None = None, env: dict | None = None) -> None:
    print("+", " ".join(str(part) for part in command), flush=True)
    subprocess.run(command, cwd=str(cwd) if cwd else None, env=env, check=True)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clean_build() -> None:
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    (DIST_DIR / "build").mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)


def build_pyinstaller(version: str) -> Path:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name",
        EXE_NAME,
        "--distpath",
        str(DIST_DIR / "build"),
        "--workpath",
        str(BUILD_DIR / "pyinstaller"),
        "--specpath",
        str(BUILD_DIR),
        str(AGENT_DIR / "run_agent.py"),
    ]
    run(command, env=env)
    executable = DIST_DIR / "build" / (EXE_NAME + (".exe" if os.name == "nt" else ""))
    if not executable.is_file():
        raise SystemExit(f"PyInstaller did not produce {executable}.")
    smoke = subprocess.run(
        [str(executable), "--version"],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = (smoke.stdout or "") + (smoke.stderr or "")
    if smoke.returncode != 0 or f"Genesis Compute Agent {version}" not in output:
        raise SystemExit(
            f"Frozen agent smoke test failed (exit {smoke.returncode}): {output.strip()[:400]}"
        )
    print(f"Smoke test passed: {output.strip()}", flush=True)
    return executable


def build_windows(manifest: dict, *, skip_installer: bool) -> list[Path]:
    if not sys.platform.startswith("win"):
        raise SystemExit("The Windows artifacts must be built on Windows.")
    version = str(manifest["version"])
    exe = build_pyinstaller(version)
    produced: list[Path] = []

    zip_name = asset_filename(manifest, "windows-x64-zip")
    zip_path = DIST_DIR / zip_name
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        archive.write(exe, f"{EXE_NAME}.exe")
        archive.write(PORTABLE_README, "README.txt")
    produced.append(zip_path)

    if skip_installer:
        print("Skipping Inno Setup installer (--skip-installer).", flush=True)
        return produced

    candidates = [
        os.environ.get("ISCC_EXE", ""),
        shutil.which("ISCC.exe") or "",
        shutil.which("iscc") or "",
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    ]
    iscc = next((item for item in candidates if item and Path(item).is_file()), None)
    if not iscc:
        raise SystemExit(
            "Inno Setup 6 (ISCC.exe) was not found. Install Inno Setup 6 or rebuild with --skip-installer."
        )
    installer_name = asset_filename(manifest, "windows-x64-installer")
    installer_stem = Path(installer_name).stem
    iss = PACKAGING_DIR / "windows" / "GenesisComputeAgent.iss"
    run(
        [
            iscc,
            "/Qp",
            f"/DAppVersion={version}",
            f"/DSourceExe={exe}",
            f"/DOutputDir={DIST_DIR}",
            f"/DOutputBaseFilename={installer_stem}",
            str(iss),
        ]
    )
    installer = DIST_DIR / installer_name
    if not installer.is_file():
        raise SystemExit(f"Inno Setup did not produce {installer}.")
    produced.insert(0, installer)
    return produced


def _deb_control(version: str) -> str:
    return (
        "Package: genesis-compute-agent\n"
        f"Version: {version}\n"
        "Section: utils\n"
        "Priority: optional\n"
        "Architecture: amd64\n"
        "Maintainer: Genesis Compute Agent Release <noreply@example.invalid>\n"
        "Installed-Size: 80\n"
        "Depends: libc6, libx11-6, libtk8.6 | libtk8.5, libxss1\n"
        "Description: Official Genesis Compute Agent\n"
        " Standalone desktop agent that pairs with a Genesis server using a\n"
        " single-use code and runs only owner-authorized isolated jobs.\n"
    )


def build_linux(manifest: dict) -> list[Path]:
    if not sys.platform.startswith("linux"):
        raise SystemExit("The Linux artifacts must be built on Linux.")
    version = str(manifest["version"])
    binary = build_pyinstaller(version)
    produced: list[Path] = []

    tar_name = asset_filename(manifest, "linux-amd64-tar")
    tar_path = DIST_DIR / tar_name
    stage = BUILD_DIR / "tar-stage" / EXE_NAME
    stage.mkdir(parents=True, exist_ok=True)
    shutil.copy2(binary, stage / EXE_NAME)
    os.chmod(stage / EXE_NAME, 0o755)
    shutil.copy2(PORTABLE_README, stage / "README.txt")
    with tarfile.open(tar_path, "w:gz") as archive:
        archive.add(stage, arcname=EXE_NAME)
    produced.append(tar_path)

    deb_name = asset_filename(manifest, "linux-amd64-deb")
    deb_path = DIST_DIR / deb_name
    root = BUILD_DIR / "deb-stage"
    if root.exists():
        shutil.rmtree(root)
    (root / "DEBIAN").mkdir(parents=True)
    (root / "usr" / "lib" / "genesis-compute-agent").mkdir(parents=True)
    (root / "usr" / "bin").mkdir(parents=True)
    (root / "usr" / "share" / "applications").mkdir(parents=True)
    (root / "DEBIAN" / "control").write_text(_deb_control(version), encoding="utf-8")
    installed = root / "usr" / "lib" / "genesis-compute-agent" / EXE_NAME
    shutil.copy2(binary, installed)
    os.chmod(installed, 0o755)
    launcher = root / "usr" / "bin" / "genesis-compute-agent"
    launcher.write_text(
        "#!/bin/sh\nexec /usr/lib/genesis-compute-agent/GenesisComputeAgent \"$@\"\n",
        encoding="utf-8",
    )
    os.chmod(launcher, 0o755)
    desktop = root / "usr" / "share" / "applications" / "genesis-compute-agent.desktop"
    desktop.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Genesis Compute Agent\n"
        "Comment=Share explicitly authorized compute with Genesis\n"
        "Exec=genesis-compute-agent\n"
        "Terminal=false\n"
        "Categories=Network;Utility;\n",
        encoding="utf-8",
    )
    dpkg_deb = shutil.which("dpkg-deb")
    if not dpkg_deb:
        raise SystemExit("dpkg-deb is required to build the .deb package (install dpkg-dev).")
    run(
        [
            dpkg_deb,
            "--root-owner-group",
            "--build",
            str(root),
            str(deb_path),
        ]
    )
    produced.append(deb_path)
    return produced


def main() -> int:
    parser = argparse.ArgumentParser(description="Build official Genesis Compute Agent artifacts.")
    parser.add_argument("--target", choices=("current", "windows", "linux"), default="current")
    parser.add_argument("--skip-installer", action="store_true")
    parser.add_argument("--no-clean", action="store_true", help="Keep previous build output where possible.")
    args = parser.parse_args()

    manifest = load_manifest()
    target = args.target
    if target == "current":
        target = "windows" if sys.platform.startswith("win") else "linux"
    if target == "windows" and not sys.platform.startswith("win"):
        raise SystemExit("Cannot build the Windows installer on this host.")
    if target == "linux" and not sys.platform.startswith("linux"):
        raise SystemExit("Cannot build Linux packages on this host.")

    print(
        f"Building Genesis Compute Agent {manifest['version']} for {target} ({platform.platform()})",
        flush=True,
    )
    if not args.no_clean:
        clean_build()
    produced = (
        build_windows(manifest, skip_installer=args.skip_installer)
        if target == "windows"
        else build_linux(manifest)
    )
    print("\nBuilt release artifacts:", flush=True)
    for path in produced:
        print(f"  {path.name}: {path.stat().st_size} bytes  sha256={sha256(path)}", flush=True)
    print("\nAll files are in agent/dist/.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
