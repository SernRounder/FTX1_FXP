#!/usr/bin/env python3
"""Generate or validate RELEASE-FILE-LIST.txt against release-root."""
from __future__ import annotations

import argparse
import os
from pathlib import Path, PurePosixPath

HEADER = "FSX v3 release package files (paths relative to this directory):"
IGNORED_DIRS = {".git", "__pycache__", "tmp"}
IGNORED_SUFFIXES = (".pyc", ".swp", ".tmp")


def _layout(root: Path) -> tuple[Path, Path, Path | None]:
    root = root.resolve()
    release_root = root / "release-root"
    if release_root.is_dir():
        return root, release_root, release_root / "RELEASE-FILE-LIST.txt"
    return root, root, None


def _collect_files(release_root: Path) -> set[str]:
    files: set[str] = set()
    for directory, names, filenames in os.walk(release_root, followlinks=False):
        names[:] = sorted(
            name for name in names
            if name not in IGNORED_DIRS and not name.startswith("out")
        )
        for filename in filenames:
            path = Path(directory) / filename
            if path.is_symlink() or filename.endswith(IGNORED_SUFFIXES):
                continue
            files.add(path.relative_to(release_root).as_posix())
    return files


def _read_entries(path: Path) -> list[str]:
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    entries = [line for line in lines if line]
    if entries and entries[0] == HEADER:
        entries.pop(0)
    for entry in entries:
        relative = PurePosixPath(entry)
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise ValueError(f"invalid relative path in {path}: {entry!r}")
    if len(entries) != len(set(entries)):
        raise ValueError(f"duplicate paths in {path}")
    return entries


def _render(files: set[str]) -> str:
    return HEADER + "\n" + "\n".join(sorted(files)) + "\n"


def write_release_file_list(root: Path) -> dict[str, int]:
    root, release_root, mirror = _layout(root)
    if mirror is not None and not mirror.exists():
        mirror.write_text(HEADER + "\n", encoding="utf-8")
    files = _collect_files(release_root)
    rendered = _render(files)
    (root / "RELEASE-FILE-LIST.txt").write_text(rendered, encoding="utf-8")
    if mirror is not None:
        mirror.write_text(rendered, encoding="utf-8")
    return {"files": len(files)}


def validate_release_file_list(root: Path) -> dict[str, int]:
    root, release_root, mirror = _layout(root)
    manifest = root / "RELEASE-FILE-LIST.txt"
    if not manifest.is_file():
        raise ValueError(f"missing release file list: {manifest}")
    listed = set(_read_entries(manifest))
    actual = _collect_files(release_root)
    missing = sorted(listed - actual)
    unlisted = sorted(actual - listed)
    if missing or unlisted:
        details = []
        if missing:
            details.append("listed but missing: " + ", ".join(missing))
        if unlisted:
            details.append("present but unlisted: " + ", ".join(unlisted))
        raise ValueError("release file list mismatch: " + "; ".join(details))
    if mirror is not None and (not mirror.is_file() or mirror.read_bytes() != manifest.read_bytes()):
        raise ValueError(f"release-root copy does not match {manifest}")
    return {"files": len(actual)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--write", action="store_true", help="regenerate the root and release-root lists")
    args = parser.parse_args()
    try:
        result = (write_release_file_list(args.root) if args.write
                  else validate_release_file_list(args.root))
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1
    action = "generated" if args.write else "verified"
    print(f"{action} RELEASE-FILE-LIST.txt: {result['files']} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
