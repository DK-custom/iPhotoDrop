"""Ручная проверка на подключённом iPhone: python tests/device_smoke.py <папка_для_копии>"""
import hashlib
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import device as dev  # noqa: E402
from library import target_path  # noqa: E402

out = sys.argv[1]
d = dev.Device()
print("info", d.submit(d.connect()).result(30))
if os.path.exists(d._cache_file()):
    os.remove(d._cache_file())
for label in ("cold", "warm"):
    t = time.time()
    assets = d.submit(d.list_assets()).result(300)
    print(f"list {label}: {len(assets)} in {time.time() - t:.1f}s; newest {assets[0]}")

photo = next(a for a in assets if not a.is_video)
video = max((a for a in assets if a.is_video), key=lambda a: a.size)
for a in (photo, video):
    t = time.time()
    try:
        th = d.submit(d.read(a.thumb_path)).result(30)
        print(f"thumb {a.name}: {len(th)} bytes {time.time() - t:.2f}s")
    except Exception as e:
        print(f"thumb {a.name}: none ({type(e).__name__})")

for a in (photo, video):
    dst, _ = target_path(out, a)
    t = time.time()
    d.submit(d.copy_file(a, dst, lambda n: None, lambda: False)).result(600)
    dt = time.time() - t
    print(f"copy {a.name} {a.size / 1e6:.1f} MB {dt:.1f}s = {a.size / 1e6 / dt:.1f} MB/s, mtime {time.ctime(os.path.getmtime(dst))}")
    h1 = hashlib.sha256(open(dst, "rb").read()).hexdigest()[:16]
    if a.size < 200 << 20:
        h2 = hashlib.sha256(d.submit(d.read(a.path)).result(120)).hexdigest()[:16]
        print("  sha match:", h1 == h2)
