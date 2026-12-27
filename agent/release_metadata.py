"""Generate release checksums, metadata, and notes for Genesis Compute Agent.

Usage:
    python agent/release_metadata.py --dist agent/dist --output agent/dist/release
    python agent/release_metadata.py --dist release-dist --output release-bundle \
        --repo redredtidxd/GCG-Genesis --published-at 2026-12-26T00:00:00Z

The script reads agent/release.json, requires every declared artifact to exist in
the distribution directory, computes its SHA-256 checksum and size, and writes:

- SHA256SUMS.txt (sha256sum-compatible)
- agent-release-metadata.json (machine-readable release/publish metadata)
- RELEASE_NOTES.md (GitHub Release body with requirements, install steps, checksums)
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AGENT_DIR = Path(__file__).resolve().parent
DEFAULT_MANIFEST = AGENT_DIR / "release.json"
DEFAULT_REPO = "redredtidxd/GCG-Genesis"


def _write_text_file(path: Path, text: str) -> None:
    """Write text with LF line endings on every platform."""
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _human_size(size: int) -> str:
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.2f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"


def _normalise_published_at(value: str | None) -> str:
    if value:
        text = value.strip()
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
    else:
        parsed = datetime.now(timezone.utc)
    return parsed.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_manifest(path: Path, version_override: str | None) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit("Release manifest must be a JSON object.")
    version = str(version_override or data.get("version") or "").strip()
    if not version:
        raise SystemExit("Release manifest has no version.")
    tag = str(data.get("tag") or f"agent-v{version}")
    if tag != f"agent-v{version}":
        raise SystemExit(
            f"Release tag {tag!r} does not match version {version!r} (expected 'agent-v{version}')."
        )
    if not data.get("changelog"):
        raise SystemExit("Release manifest must include a changelog.")
    if not data.get("requirements"):
        raise SystemExit("Release manifest must include requirements.")
    if not data.get("assets"):
        raise SystemExit("Release manifest has no assets.")
    data["version"] = version
    data["tag"] = tag
    return data


def build_release(
    *,
    manifest: dict[str, Any],
    dist_dir: Path,
    published_at: str,
    repo: str,
) -> dict[str, Any]:
    version = str(manifest["version"])
    tag = str(manifest["tag"])
    assets: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    seen_files: set[str] = set()
    for raw_asset in manifest.get("assets", []):
        if not isinstance(raw_asset, dict):
            raise SystemExit("Every release asset must be an object.")
        key = str(raw_asset.get("key") or "").strip()
        filename = str(raw_asset.get("filename") or "").replace("{version}", version)
        if not key or not filename:
            raise SystemExit("Every release asset needs a key and filename.")
        if key in seen_keys:
            raise SystemExit(f"Duplicate release asset key: {key}")
        if Path(filename).name != filename:
            raise SystemExit(f"Release asset filename must not contain path separators: {filename}")
        if filename in seen_files:
            raise SystemExit(f"Duplicate release asset filename: {filename}")
        seen_keys.add(key)
        seen_files.add(filename)
        path = dist_dir / filename
        if not path.is_file():
            raise SystemExit(
                f"Missing release artifact: {path}. Build it or download all workflow artifacts first."
            )
        size = path.stat().st_size
        digest = sha256_file(path)
        assets.append(
            {
                "key": key,
                "os": raw_asset.get("os"),
                "os_label": raw_asset.get("os_label"),
                "arch": raw_asset.get("arch"),
                "kind": raw_asset.get("kind"),
                "label": raw_asset.get("label"),
                "filename": filename,
                "size_bytes": size,
                "sha256": digest,
                "description": raw_asset.get("description", ""),
                "requirements": list(raw_asset.get("requirements") or []),
                "install_steps": list(raw_asset.get("install_steps") or []),
                "github_url": f"https://github.com/{repo}/releases/download/{tag}/{filename}",
            }
        )
    architectures = sorted({str(asset.get("arch")) for asset in assets if asset.get("arch")})
    return {
        "schema": "genesis.agent-release.v1",
        "name": manifest.get("name", "Genesis Compute Agent"),
        "version": version,
        "tag": tag,
        "release_date": published_at[:10],
        "published_at": published_at,
        "protocol_version": manifest.get("protocol_version", 1),
        "minimum_genesis_version": manifest.get("minimum_genesis_version"),
        "architectures": architectures,
        "release_page": f"https://github.com/{repo}/releases/tag/{tag}",
        "requirements": list(manifest.get("requirements") or []),
        "changelog": list(manifest.get("changelog") or []),
        "notes": list(manifest.get("notes") or []),
        "os_support": list(manifest.get("os_support") or []),
        "assets": assets,
    }


def render_checksums(metadata: dict[str, Any]) -> str:
    lines = [f"{asset['sha256']}  {asset['filename']}" for asset in metadata["assets"]]
    return "\n".join(lines) + "\n"


def render_release_notes(metadata: dict[str, Any]) -> str:
    lines: list[str] = [
        f"# {metadata['name']} {metadata['version']}",
        "",
        f"- **Release tag:** `{metadata['tag']}`",
        f"- **Published:** {metadata['published_at']}",
        f"- **Architectures:** {', '.join(metadata.get('architectures') or [])}",
        f"- **Protocol:** v{metadata.get('protocol_version', 1)}",
        f"- **Minimum Genesis version:** {metadata.get('minimum_genesis_version') or 'not specified'}",
        f"- **Release page:** {metadata.get('release_page')}",
        "",
        "## Changelog",
        "",
    ]
    lines.extend(f"- {item}" for item in metadata.get("changelog") or [])
    lines.extend(
        [
            "",
            "## Downloads and SHA-256 checksums",
            "",
            "| OS | Architecture | Package | File | Size | SHA-256 |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for asset in metadata["assets"]:
        lines.append(
            "| {os_label} | {arch} | {label} | `{filename}` | {size} | `{sha256}` |".format(
                os_label=asset.get("os_label") or asset.get("os") or "",
                arch=asset.get("arch") or "",
                label=asset.get("label") or asset.get("kind") or "",
                filename=asset["filename"],
                size=_human_size(int(asset["size_bytes"])),
                sha256=asset["sha256"],
            )
        )
    lines.extend(
        [
            "",
            "Verify downloads before running them:",
            "",
            "```bash",
            "sha256sum -c SHA256SUMS.txt",
            "```",
            "",
            "PowerShell:",
            "",
            "```powershell",
            "Get-FileHash .\\<artifact> -Algorithm SHA256",
            "```",
            "",
            "Compare the result with the table above, `SHA256SUMS.txt`, or the checksum shown in",
            "Genesis under **Workers > Download Official Agent**.",
            "",
            "## Requirements",
            "",
        ]
    )
    lines.extend(f"- {item}" for item in metadata.get("requirements") or [])
    for support in metadata.get("os_support") or []:
        if not isinstance(support, dict):
            continue
        lines.extend(
            [
                "",
                f"### {support.get('os_label') or support.get('os')}",
                "",
                f"- Support level: `{support.get('support')}`",
                f"- Architecture: `{support.get('arch')}`",
                f"- Details: {support.get('details')}",
            ]
        )
    lines.extend(["", "## Installation instructions", ""])
    for asset in metadata["assets"]:
        lines.extend(
            [
                f"### {asset.get('label') or asset['key']} (`{asset['filename']}`)",
                "",
                asset.get("description") or "",
                "",
            ]
        )
        if asset.get("requirements"):
            lines.append("Requirements:")
            lines.extend(f"- {item}" for item in asset["requirements"])
            lines.append("")
        steps = asset.get("install_steps") or []
        if steps:
            lines.extend(f"{index}. {step}" for index, step in enumerate(steps, start=1))
            lines.append("")
        lines.append(f"Download: {asset['github_url']}")
        lines.append("")
    lines.extend(["## Notes", ""])
    lines.extend(f"- {item}" for item in metadata.get("notes") or [])
    lines.extend(
        [
            "",
            "## Release build verification",
            "",
            "- Windows artifacts are built on a Windows runner and smoke-tested: `--version`, `--help`,",
            "  `--detect-hardware`, portable ZIP extraction, silent installer verification, and silent",
            "  uninstall verification.",
            "- Linux artifacts are built on Ubuntu 22.04 and smoke-tested there: `--version`, `--help`,",
            "  `--detect-hardware`, tarball extraction, `.deb` install/remove, and a headless GUI launch",
            "  check under Xvfb.",
            "- Agent update downloads are verified against the SHA-256 and artifact identity in this",
            "  release metadata and are never executed automatically.",
            "",
        ]
    )
    return "\n".join(lines)


def write_release_files(
    *,
    manifest_path: Path,
    dist_dir: Path,
    output_dir: Path,
    published_at: str | None,
    repo: str,
    version_override: str | None = None,
) -> dict[str, Any]:
    manifest = _load_manifest(manifest_path, version_override)
    published = _normalise_published_at(published_at)
    metadata = build_release(
        manifest=manifest,
        dist_dir=dist_dir,
        published_at=published,
        repo=repo,
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    checksums = render_checksums(metadata)
    _write_text_file(output_dir / "SHA256SUMS.txt", checksums)
    _write_text_file(
        output_dir / "agent-release-metadata.json",
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n",
    )
    _write_text_file(output_dir / "RELEASE_NOTES.md", render_release_notes(metadata))
    return metadata


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Genesis Compute Agent release metadata.")
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--dist", default=str(AGENT_DIR / "dist"))
    parser.add_argument("--output", default=str(AGENT_DIR / "dist" / "release"))
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--published-at", default="")
    parser.add_argument("--expected-tag", default="")
    parser.add_argument("--expected-version", default="")
    args = parser.parse_args(argv)

    manifest = _load_manifest(Path(args.manifest), args.expected_version or None)
    if args.expected_tag and manifest["tag"] != args.expected_tag:
        raise SystemExit(
            f"Tag mismatch: manifest declares {manifest['tag']!r}, expected {args.expected_tag!r}."
        )
    metadata = write_release_files(
        manifest_path=Path(args.manifest),
        dist_dir=Path(args.dist),
        output_dir=Path(args.output),
        published_at=args.published_at or None,
        repo=args.repo,
        version_override=args.expected_version or None,
    )
    print(
        f"Generated release metadata for {metadata['name']} {metadata['version']} "
        f"({len(metadata['assets'])} assets, published {metadata['published_at']})."
    )
    for asset in metadata["assets"]:
        print(f"  {asset['filename']}: {asset['size_bytes']} bytes sha256={asset['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
