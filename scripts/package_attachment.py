"""Pack thesis attachment zip (5173 frontend source; excludes venv, node_modules, dist, BERT)."""
from __future__ import annotations

import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = Path(r"D:\项目附件")
MANUAL_SRC = OUT_DIR / "智比购系统使用说明书.md"
MANUAL_IN_ZIP = "智比购系统使用说明书.md"

EXCLUDE_DIRS = {
    "venv",
    "node_modules",
    ".git",
    "__pycache__",
    ".pytest_cache",
    "category_classifier",
    "cookies",
    ".cursor",
    "mcps",
    "agent-transcripts",
    "test_results",
    ".vite",
    "docs",
    "dist",
}
EXCLUDE_FILES = {
    ".env",
    ".env.local",
    "PROJECT_FULL_EXPORT.txt",
    "nul",
    "ATTACHMENT_MANUAL.md",
    "智比购系统使用说明书.md",
}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".log")

REQUIRED = [
    "app.py",
    "init_db.py",
    "generate_test_data.py",
    "requirements.txt",
    ".env.example",
    "data/demo_seed_products.json",
    "frontend/package.json",
    "frontend/vite.config.js",
    "frontend/src/main.js",
    "frontend/src/App.vue",
    "scripts/start_dev.bat",
]


def should_exclude(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if any(part in EXCLUDE_DIRS for part in rel.parts):
        return True
    if path.name in EXCLUDE_FILES:
        return True
    if path.suffix in EXCLUDE_SUFFIXES:
        return True
    if "category_classifier" in rel.as_posix():
        return True
    return False


def main() -> None:
    for rel in REQUIRED:
        if not (ROOT / rel).is_file():
            raise SystemExit(f"Missing required file: {rel}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    zip_cn = OUT_DIR / f"智比购系统附件_{date.today():%Y%m%d}.zip"
    if zip_cn.exists():
        zip_cn.unlink()

    count = 0
    with zipfile.ZipFile(zip_cn, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            if not path.is_file():
                continue
            if should_exclude(path):
                continue
            if path.name == "package_attachment.py" and "scripts" in path.parts:
                continue
            arc = path.relative_to(ROOT).as_posix()
            zf.write(path, arc)
            count += 1

        if MANUAL_SRC.is_file():
            zf.write(MANUAL_SRC, MANUAL_IN_ZIP)

    size_mb = zip_cn.stat().st_size / (1024 * 1024)
    print(f"Created: {zip_cn}")
    print(f"Files: {count}  Size: {size_mb:.2f} MB")
    if size_mb > 50:
        print("WARNING: zip exceeds 50 MB")


if __name__ == "__main__":
    main()
