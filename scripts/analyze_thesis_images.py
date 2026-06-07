import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

doc = Path(r"C:\Users\29411\OneDrive\Desktop\论文最终定稿\202283290130庞相玉定稿打印.docx")


def emu_cm(v: int) -> float:
    return round(v / 914400 * 2.54, 2)


with zipfile.ZipFile(doc) as z:
    xml = z.read("word/document.xml").decode("utf-8", errors="replace")

extents = re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', xml)
sizes = [(emu_cm(int(w)), emu_cm(int(h))) for w, h in extents]
fig_captions = re.findall(r"图\s*([\d\.\-]+)", xml)

print("images:", len(sizes))
print("figure captions (图 x.x):", len(fig_captions))
print("unique WxH:", len(set(sizes)))

width_buckets = defaultdict(list)
for w, h in sizes:
    width_buckets[round(w, 1)].append(h)

print("\n--- width buckets ---")
for w in sorted(width_buckets):
    hs = width_buckets[w]
    print(f"  {w:>5} cm wide: {len(hs):2d}  height {min(hs):.2f}–{max(hs):.2f} cm")

heights = [h for _, h in sizes]
widths = [w for w, _ in sizes]
print(f"\nwidth  min/median/max: {min(widths)} / {sorted(widths)[len(widths)//2]} / {max(widths)} cm")
print(f"height min/median/max: {min(heights)} / {sorted(heights)[len(heights)//2]} / {max(heights)} cm")

# outliers
target_w = 14.8
outliers = [(i + 1, w, h) for i, (w, h) in enumerate(sizes) if abs(w - target_w) > 0.8 or h > 9.5 or h < 5]
print(f"\noutliers vs target width {target_w}cm or height>9.5cm or height<5cm:")
for idx, w, h in outliers:
    print(f"  #{idx:2d}  {w} x {h} cm")
