import re
import zipfile
from collections import Counter
from pathlib import Path

doc = Path(r"C:\Users\29411\OneDrive\Desktop\论文最终定稿\202283290130庞相玉定稿打印.docx")
if not doc.exists():
    print("FILE_NOT_FOUND:", doc)
    raise SystemExit(1)

with zipfile.ZipFile(doc) as z:
    xml = z.read("word/document.xml").decode("utf-8", errors="replace")

extents = re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', xml)
print("image_extent_count:", len(extents))


def emu_cm(v: int) -> float:
    return round(v / 914400 * 2.54, 2)


if extents:
    sizes = [(emu_cm(int(w)), emu_cm(int(h))) for w, h in extents]
    c = Counter(sizes)
    print("unique size pairs:", len(c))
    print("top 20 (cm w x h, count):")
    for (w, h), n in c.most_common(20):
        print(f"  {w} x {h}  -> {n}")
    ws = [int(w) for w, _ in extents]
    print(
        "width cm: min",
        emu_cm(min(ws)),
        "max",
        emu_cm(max(ws)),
        "median",
        emu_cm(sorted(ws)[len(ws) // 2]),
    )
