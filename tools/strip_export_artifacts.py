"""Remove accidental export banner lines (SIZE:/====) from project Python files."""
from __future__ import annotations

import re
import sys
from pathlib import Path

_LEADING_SIZE = re.compile(r"^SIZE:\s*\d+\s*$")
_LINE_ONLY_EQ = re.compile(r"^=+\s*$")


def clean_file(path: Path) -> bool:
    raw = path.read_text(encoding="utf-8", errors="replace")
    ends_with_nl = raw.endswith("\n")
    lines = raw.splitlines()

    orig = lines[:]
    while lines and _LEADING_SIZE.match(lines[0]):
        lines.pop(0)
    while lines and _LINE_ONLY_EQ.match(lines[0]):
        lines.pop(0)
    while lines and _LINE_ONLY_EQ.match(lines[-1]):
        lines.pop()

    if lines == orig:
        return False
    out = "\n".join(lines)
    if ends_with_nl or not out:
        out += "\n"
    path.write_text(out, encoding="utf-8")
    return True


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    changed = []
    for path in sorted(root.rglob("*.py")):
        if "venv" in path.parts:
            continue
        try:
            if clean_file(path):
                changed.append(path.relative_to(root))
        except OSError as e:
            print(f"skip {path}: {e}", file=sys.stderr)
    for p in changed:
        print(p)
    print(f"cleaned {len(changed)} file(s)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
