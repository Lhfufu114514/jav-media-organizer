# -*- coding: utf-8 -*-
"""JavDB 抓取：搜索 → 详情（封面/标题/演员/标签/磁力）。
比 javbus 多覆盖 FC2、无码、部分欧美；javbus 没有的条目这里常有。
用法: python javdb.py IPX-236 [FC2-PPV-3104502 ...]
"""
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

from config import PROXY
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BASE = "https://javdb.com"
_JAR = http.cookiejar.CookieJar()
_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}),
    urllib.request.HTTPCookieProcessor(_JAR))
_AGED = [False]
COOKIE_FILE = os.path.join(__import__("config").INDEX_DIR, "javdb_cookie.txt")


def _cookie():
    """用户从浏览器 Network 面板复制的整行 cookie（含 HttpOnly 那几条）。"""
    try:
        with open(COOKIE_FILE, "r", encoding="utf-8") as f:
            c = f.read().strip()
        if c.lower().startswith("cookie:"):
            c = c[7:].strip()
        return c
    except OSError:
        return ""


def _raw(url, timeout=30):
    headers = {
        "User-Agent": UA,
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Referer": BASE + "/",
    }
    ck = _cookie()
    if ck:
        headers["Cookie"] = ck
    req = urllib.request.Request(url, headers=headers)
    with _OPENER.open(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def _pass_gate(html):
    """首次访问会弹 18+ 门，跟着它的 /over18 链接走一次即可。"""
    m = re.search(r'href="(/over18\?respond=1[^"]*)"', html)
    if m:
        _raw(BASE + m.group(1).replace("&amp;", "&"))
    _AGED[0] = True


def get(url, timeout=30):
    html = _raw(url, timeout)
    if not _AGED[0] and "over18-modal" in html:
        _pass_gate(html)
        html = _raw(url, timeout)
    return html


def norm(code):
    return re.sub(r"[\s_]+", "-", code.strip().upper())


def search(code):
    """返回 [{href, title, cover, code}]"""
    q = urllib.parse.quote(norm(code))
    html = get(f"{BASE}/search?f=all&q={q}")
    out = []
    for m in re.finditer(
            r'<a href="(/v/[^"]+)" class="box" title="([^"]*)">(.*?)</a>', html, re.S):
        href, ttl, body = m.group(1), m.group(2), m.group(3)
        cov = re.search(r'<img[^>]+src="([^"]+)"', body)
        vt = re.search(r'<div class="video-title">\s*<strong>([^<]+)</strong>', body)
        out.append({
            "href": BASE + href,
            "title": vt.group(1).strip() if vt else ttl.strip(),
            "cover": cov.group(1) if cov else "",
            "code": (vt.group(1).strip() if vt else ""),
        })
    return out


def detail(href):
    html = get(href)
    d = {"url": href}
    m = re.search(r"<title>\s*([\s\S]*?)\s*\|\s*JavDB", html)
    full = ""
    if m:
        full = re.sub(r"\s+", " ", m.group(1)).strip()
    d["full_title"] = full
    mc = re.search(r"^([A-Za-z0-9]+-\d+)", full) or re.search(r"^([A-Za-z0-9]+-\d+)", full, )
    d["code"] = mc.group(1).upper() if mc else ""
    d["title"] = full
    m = re.search(r'og:image"\s+content="([^"]+)"', html)
    if not m:
        m = re.search(r'<img[^>]+class="video-cover"[^>]+src="([^"]+)"', html)
    d["cover"] = m.group(1) if m else ""

    # 只在「番號」开始的资料面板里取演员/标签，避开导航栏
    start = html.find("<strong>番號:</strong>")
    end = html.find('id="magnets-content"')
    if end < 0:
        end = html.find("磁力")
    panel = html[start:end] if start > 0 and end > start else html

    def grab(kind, pattern):
        seg = re.search(r"<strong>%s:</strong>([\s\S]{0,1200}?)</div>" % kind, panel)
        if not seg:
            return []
        return list(dict.fromkeys(re.findall(pattern, seg.group(1))))

    d["actors"] = grab("演員", r'href="/actors/[^"]*"[^>]*>([^<]+)</a>')
    d["tags"] = grab("類別", r'href="/tags\?[^"]*"[^>]*>([^<]+)</a>')
    md = re.search(r"<strong>日期:</strong>[\s\S]{0,80}?<span class=\"value\">([^<]*)</span>", panel)
    d["date"] = md.group(1).strip() if md else ""
    d["magnets"] = list(dict.fromkeys(
        re.findall(r'href="(magnet:[^"]+)"', html)))
    d["magnets"] = [x.replace("&amp;", "&") for x in d["magnets"]]
    return d


def _fc2_id(code):
    m = re.search(r"(?i)fc2[\s\-_]*(?:ppv)?[\s\-_]*(\d{5,9})", code)
    return m.group(1) if m else ""


def find(code):
    """搜索并取番号完全一致的那一条，再抓详情。
    javdb 把 FC2 记成 `FC2-<数字>`（没有 PPV），查询用数字即可。"""
    orig = norm(code)
    fid = _fc2_id(code)
    if fid:
        want = "FC2-" + fid
        query = fid
    else:
        want = orig
        query = orig
    for it in search(query):
        if norm(it["code"]) == norm(want):
            d = detail(it["href"])
            if not d.get("cover") and it.get("cover"):
                d["cover"] = it["cover"]
            d["code"] = want if fid else d.get("code") or want
            return d
    return None


if __name__ == "__main__":
    for c in sys.argv[1:]:
        d = find(c)
        if not d:
            print(c, "未找到")
        else:
            print(json.dumps({k: d[k] for k in ("code", "title", "cover", "actors", "date")},
                             ensure_ascii=False)[:400])
            print("   标签:", d["tags"][:8], "| 磁力:", len(d["magnets"]))
        time.sleep(1)

