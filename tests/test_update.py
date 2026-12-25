"""Обновление без сети: python tests/test_update.py → ok"""
import hashlib
import io
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
import update  # noqa: E402

body = os.urandom(700_000)
sha = hashlib.sha256(body).hexdigest()


def rel(tag="v1.10.0", **kw):
    v = tag.lstrip("v")
    a = {"name": f"iPhotoDrop-Setup-{v}.exe", "size": len(body), "digest": "sha256:" + sha,
         "browser_download_url": update.ASSET_URL + f"{tag}/iPhotoDrop-Setup-{v}.exe"}
    a.update(kw)
    return {"tag_name": tag, "assets": [a], "body": "что нового"}


u = update.find_update(rel(), "1.9.9")               # сравниваются числа, а не строки
assert u and u["version"] == "1.10.0" and u["sha256"] == sha
assert update.find_update(rel("v1.9.9"), "1.9.9") is None
assert update.find_update(rel("v1.9.8"), "1.9.9") is None
assert update.find_update(rel("мусор"), "1.0.0") is None and update.find_update({}, "1.0.0") is None
assert update.find_update(rel(digest=None), "1.0.0") is None                                    # нет суммы
assert update.find_update(rel(browser_download_url="https://evil.example/x.exe"), "1.0.0") is None
assert update.find_update({**rel(), "prerelease": True}, "1.0.0") is None

update.FOLDER = tempfile.mkdtemp()
update._open = lambda url: io.BytesIO(body)
seen = []
path = update.download(u, seen.append)
assert open(path, "rb").read() == body and seen[-1] == len(body)
os.remove(path)
assert update.download(u, cancelled=lambda: True) is None and not os.listdir(update.FOLDER)
update._open = lambda url: io.BytesIO(body[:-1] + b"x")                                          # подмена
try:
    update.download({**u, "sha256": "0" * 64})
    raise SystemExit("ожидалась ошибка")
except IOError:
    assert not os.listdir(update.FOLDER)
print("ok")
