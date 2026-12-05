import json, os, re, urllib.request, urllib.parse

from config import INDEX_DIR
OUT = os.path.join(INDEX_DIR, "covers")
from config import PROXY
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

os.makedirs(OUT, exist_ok=True)
data = json.load(open(os.path.join(HERE, "anime_raw.json"), encoding="utf-8"))
opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
ok = 0
for entry in data:
    for s in entry["subjects"][:1]:
        url = s.get("cover") or ""
        if not url:
            continue
        name = f"{s['id']}.jpg"
        dst = os.path.join(OUT, name)
        if os.path.exists(dst) and os.path.getsize(dst) > 2000:
            ok += 1
            continue
        try:
            req = urllib.request.Request(url)
            req.add_header("User-Agent", UA)
            req.add_header("Referer", "https://bgm.tv/")
            with opener.open(req, timeout=30) as r:
                b = r.read()
            if len(b) > 2000:
                open(dst, "wb").write(b)
                ok += 1
                print("ok", name, len(b) // 1024, "KB", (s.get("name_cn") or s["name"])[:20])
        except Exception as e:
            print("fail", name, e)
print("封面完成:", ok)
