#!/usr/bin/env python3
"""
将仓库导出为单个 TXT，便于交给写作类 LLM 通读项目。

- SECTION 1：完整文件清单（相对路径 + 字节大小），不排除任何路径。
- SECTION 2：在正文中展开的文件内容（文本且体积小于 --max-mb）。
  默认不展开 node_modules、.git、venv 等依赖/缓存目录内的**正文**（清单里仍有），
  避免单文件数 GB。需要时用 --include-vendor-content。
"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from pathlib import Path

VENDOR_SEGMENT = frozenset(
    {
        "node_modules",
        ".git",
        "__pycache__",
        ".venv",
        "venv",
        ".pytest_cache",
        ".mypy_cache",
        ".tox",
    }
)

BINARY_EXT = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".ico",
        ".pdf",
        ".zip",
        ".gz",
        ".7z",
        ".rar",
        ".woff",
        ".woff2",
        ".eot",
        ".ttf",
        ".otf",
        ".sqlite",
        ".db",
        ".mp3",
        ".mp4",
        ".webm",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".pyc",
        ".pyo",
        ".class",
        ".jar",
    }
)


def rel_has_vendor(rel: Path) -> bool:
    for p in rel.parts:
        if p in VENDOR_SEGMENT:
            return True
        if p.endswith(".egg-info"):
            return True
    return False


def is_probably_text(path: Path, max_scan: int = 12_000) -> bool:
    ext = path.suffix.lower()
    if ext in BINARY_EXT:
        return False
    try:
        with open(path, "rb") as f:
            chunk = f.read(max_scan)
    except OSError:
        return False
    if not chunk:
        return True
    if b"\x00" in chunk:
        return False
    try:
        chunk.decode("utf-8")
        return True
    except UnicodeDecodeError:
        try:
            chunk.decode("gbk")
            return True
        except UnicodeDecodeError:
            return False


def read_text_body(path: Path) -> tuple[str, str]:
    raw = path.read_bytes()
    for enc in ("utf-8", "gbk"):
        try:
            return enc, raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return "utf-8", raw.decode("utf-8", errors="replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=None)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--max-mb", type=float, default=2.0)
    ap.add_argument(
        "--include-vendor-content",
        action="store_true",
        help="依赖目录内文件也写入正文（仍受 max-mb 与二进制检测限制）",
    )
    args = ap.parse_args()

    script_dir = Path(__file__).resolve().parent
    root = (args.root or script_dir.parent).resolve()
    out_path = (args.out or (root / "PROJECT_FULL_EXPORT.txt")).resolve()
    if not root.is_dir():
        raise SystemExit(f"root not found: {root}")
    max_bytes = int(max(args.max_mb, 0.05) * 1024 * 1024)

    all_files: list[tuple[Path, int]] = []
    for dirpath, _dirnames, filenames in os.walk(root, followlinks=False, topdown=True):
        dp = Path(dirpath)
        for fn in filenames:
            fp = dp / fn
            try:
                st = fp.stat()
                sz = st.st_size
            except OSError:
                sz = -1
            try:
                rel = fp.relative_to(root)
            except ValueError:
                continue
            if rel.as_posix() == "PROJECT_FULL_EXPORT.txt":
                continue
            all_files.append((rel, sz))

    all_files.sort(key=lambda x: x[0].as_posix().lower())

    utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts: list[str] = [
        "=" * 88,
        "PROJECT FULL EXPORT (auto-generated)",
        f"Generated: {utc}",
        f"Root: {root}",
        f"Total files in manifest: {len(all_files)}",
        "",
        "【中文说明】",
        "SECTION 1：仓库内每一个文件的相对路径与字节大小（含 node_modules、.git、二进制等），无遗漏。",
        "SECTION 2：在满足「可读文本 + 体积上限」的条件下内联文件正文；默认不展开 node_modules/.git/venv 等依赖目录内的正文（避免单个 txt 达数 GB）。",
        "若需要连依赖目录里的小文本也展开，请用：python scripts/export_project_to_txt.py --include-vendor-content --max-mb 5",
        "",
        "SECTION 1 — every file path and byte size (tab-separated).",
        "SECTION 2 — inline text bodies per rules in script docstring.",
        f"include_vendor_content={args.include_vendor_content} max_body_bytes={max_bytes}",
        f"Summary: manifest={len(all_files)} bodies_inlined=(see end of SECTION 2 generation)",
        "=" * 88,
        "",
        "SECTION 1 — COMPLETE FILE MANIFEST",
        "-" * 72,
    ]
    for rel, sz in all_files:
        parts.append(f"{rel.as_posix()}\t{sz}")

    parts.extend(
        [
            "",
            "=" * 88,
            "SECTION 2 — FILE CONTENTS",
            "-" * 72,
            "",
        ]
    )

    written = 0
    skipped: dict[str, int] = {}

    def skip(reason: str) -> None:
        skipped[reason] = skipped.get(reason, 0) + 1

    for rel, sz in all_files:
        abs_path = root / rel
        if not args.include_vendor_content and rel_has_vendor(rel):
            skip("vendor_path_no_body")
            continue
        if sz < 0 or sz > max_bytes:
            skip("size_skip")
            continue
        if not is_probably_text(abs_path):
            skip("binary_or_encoding")
            continue
        try:
            enc, body = read_text_body(abs_path)
        except OSError as e:
            skip(f"os:{e}")
            continue

        parts.extend(
            [
                "",
                "=" * 88,
                f"FILE: {rel.as_posix()}",
                f"SIZE_BYTES: {sz}",
                f"ENCODING_USED: {enc}",
                "-" * 72,
                body.rstrip("\n"),
            ]
        )
        written += 1

    # fix summary line in header (written known only after loop)
    hdr_marker = "Summary: manifest="
    for i, line in enumerate(parts):
        if line.startswith(hdr_marker):
            parts[i] = f"Summary: manifest={len(all_files)} bodies_inlined={written} skip_reasons={skipped}"
            break
    out_path.write_text("\n".join(parts), encoding="utf-8", errors="strict")
    mb = out_path.stat().st_size / 1024 / 1024
    print(f"Wrote {out_path} ({mb:.2f} MiB)")
    print(f"bodies: {written} skipped: {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
