#!/usr/bin/env python3
"""
Merge project text sources into a single file for offline / AI analysis.

Excludes: raster images, .env, venv, __pycache__, .git, this output file.
Binary-looking files (NUL in first bytes) get a placeholder line only.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "PROJECT_FULL_SOURCE_EXPORT.txt"

SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    "terminals",
}

SKIP_FILES = {OUT.name, ".env"}

IMAGE_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
    ".ico",
    ".heic",
    ".heif",
    ".avif",
    ".jfif",
}

SEP = "=" * 88


def _is_probably_binary(data: bytes) -> bool:
    if not data:
        return False
    sample = data[:8192]
    return b"\0" in sample


def iter_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            p = Path(dirpath) / fn
            rel = p.relative_to(ROOT)
            if rel.parts and rel.parts[0] in SKIP_DIRS:
                continue
            if p.name in SKIP_FILES:
                continue
            if p.suffix.lower() in IMAGE_EXT:
                continue
            yield p


def main() -> None:
    lines: list[str] = []
    binary_paths: list[str] = []

    header = [
        "PROJECT: ecommerce_price_comparison",
        "EXPORT: text sources; raster images and .env excluded; not this file while writing",
        f"IMAGE_EXT skipped: {', '.join(sorted(IMAGE_EXT))}",
        f"DIRS skipped: {', '.join(sorted(SKIP_DIRS))}",
        SEP,
        "",
    ]
    lines.extend(header)

    paths = sorted(iter_files(), key=lambda x: str(x).lower())
    for path in paths:
        rel = path.relative_to(ROOT).as_posix()
        try:
            raw = path.read_bytes()
        except OSError as e:
            lines.append("")
            lines.append(SEP)
            lines.append(f"FILE: {rel}")
            lines.append(SEP)
            lines.append(f"[read error: {e}]")
            lines.append("")
            continue

        lines.append("")
        lines.append(SEP)
        lines.append(f"FILE: {rel}")
        lines.append(SEP)

        if _is_probably_binary(raw):
            binary_paths.append(rel)
            lines.append(f"[binary or non-text skipped — {path.stat().st_size} bytes]")
            lines.append("")
            continue

        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = raw.decode("gbk", errors="replace")
                lines.append("[decoded as GBK with replacements]")
            except Exception:
                binary_paths.append(rel)
                lines.append("[binary or unknown encoding skipped]")
                lines.append("")
                continue

        lines.append(text.rstrip("\n"))
        lines.append("")

    if binary_paths:
        lines.append("")
        lines.append(SEP)
        lines.append("BINARY_SKIPPED_PATHS")
        lines.append(SEP)
        for rel in binary_paths:
            lines.append(rel)
        lines.append("")

    OUT.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"Wrote {OUT} ({len(paths)} files scanned, {len(binary_paths)} binary placeholders)")


if __name__ == "__main__":
    main()

