#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""萌娘百科分类 -> 补充标签"""
import json
import os
import re
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
from config import PROXY
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
API = "https://zh.moegirl.org.cn/api.php"

JUNK = re.compile(r"(含有|需要|使用|页面|模板|文件|图像|没有|缺少|维基|导航|条目|分类|"
                  r"引用|来源|待|失效|存档|隐藏|剧透|图片|文字|链接|资料|维护|"
                  r"共\d|相关|作品列表|年动画|动画作品|日本|电视|节目|^[\d]{4})")


def api(params):
    params = dict(params)
    params.setdefault("format", "json")
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Accept-Language", "zh-CN,zh;q=0.9")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    with opener.open(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def find_page(kw):
    try:
        r = api({"action": "query", "list": "search", "srsearch": kw, "srlimit": 3})
        hits = r.get("query", {}).get("search", [])
        if hits:
            return hits[0]["title"]
    except Exception as e:
        print("   search err", kw, e)
    return None


def categories(title):
    try:
        r = api({"action": "query", "titles": title, "prop": "categories",
                 "cllimit": 200, "clshow": "!hidden"})
        pages = r.get("query", {}).get("pages", {})
        out = []
        for pid, p in pages.items():
            for c in p.get("categories", []):
                name = c["title"].split(":", 1)[-1]
                if JUNK.search(name) or len(name) > 14:
                    continue
                out.append(name)
        return out
    except Exception as e:
        print("   cat err", title, e)
        return []


def main():
    data = json.load(open(os.path.join(HERE, "anime_raw.json"), encoding="utf-8"))
    res = []
    for entry in data:
        names = []
        for s in entry["subjects"]:
            for n in (s.get("name_cn"), s.get("name")):
                if n and n not in names:
                    names.append(n)
        page, cats = None, []
        for n in names[:3]:
            page = find_page(n)
            if page:
                cats = categories(page)
                if cats:
                    break
            time.sleep(1.0)
        print(f"{entry['folder'][:40]:42s} -> {page} | {' / '.join(cats[:10])}")
        res.append({"folder": entry["folder"], "page": page, "cats": cats})
        time.sleep(1.2)
    json.dump(res, open(os.path.join(HERE, "moe_cats.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("写出 moe_cats.json")


if __name__ == "__main__":
    main()
