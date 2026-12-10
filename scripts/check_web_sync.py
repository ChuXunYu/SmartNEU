"""Verify that neu-lite/web and neu-lite-android/assets stay strictly in sync."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

IGNORED = {".DS_Store", "Thumbs.db"}


def collect_hashes(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name not in IGNORED:
            rel = path.relative_to(root).as_posix()
            result[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    web_dir = repo_root / "neu-lite" / "web"
    assets_dir = repo_root / "neu-lite-android" / "assets"

    if not web_dir.is_dir() or not assets_dir.is_dir():
        print(f"ERROR: Expected directories not found: {web_dir}, {assets_dir}", file=sys.stderr)
        return 2

    web_files = collect_hashes(web_dir)
    asset_files = collect_hashes(assets_dir)

    only_web = sorted(set(web_files) - set(asset_files))
    only_assets = sorted(set(asset_files) - set(web_files))
    mismatched = sorted(k for k in set(web_files) & set(asset_files) if web_files[k] != asset_files[k])

    if not only_web and not only_assets and not mismatched:
        print(f"[OK] Web UI assets in sync ({len(web_files)} files).")
        return 0

    print("ERROR: neu-lite/web and neu-lite-android/assets are out of sync!", file=sys.stderr)
    for name in only_web:
        print(f"  Only in neu-lite/web: {name}", file=sys.stderr)
    for name in only_assets:
        print(f"  Only in neu-lite-android/assets: {name}", file=sys.stderr)
    for name in mismatched:
        print(f"  Content differs: {name}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
