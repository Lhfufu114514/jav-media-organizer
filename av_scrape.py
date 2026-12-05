#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
JAV 本地资料库整理器
- 从目录/文件名识别番号 -> javbus 详情 -> 标签/封面/磁力
- 目录改名为番号, 内含: 视频 + cover.jpg + 磁力.txt
- 识别不了 -> 移动到 _未整理/
- 全程写 progress.jsonl 支持断点续跑, rollback.jsonl 支持回滚
"""
import argparse
import json
import os
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request

from config import AV_BASE as BASE
HERE = os.path.dirname(os.path.abspath(__file__))
PROGRESS = os.path.join(HERE, "progress.jsonl")
ROLLBACK = os.path.join(HERE, "rollback.jsonl")
UNSORTED = os.path.join(BASE, "_未整理")

from config import PROXY
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".wmv", ".ts", ".mov", ".m4v", ".rmvb", ".flv", ".iso"}

# 明显不是番号的 token
BLOCK = {
    "MP4", "MKV", "AVI", "WMV", "TS", "MOV", "M4V", "RMVB", "FLV", "ISO",
    "FHD", "HD", "UHD", "BD", "BDRIP", "WEB", "WEBDL", "DL", "HEVC", "X265",
    "X264", "AAC", "FLAC", "CHS", "CHT", "GB", "BIG5", "EP", "VOL", "CD",
    "DVD", "SP", "OVA", "NCOP", "NCED", "PV", "CM", "MENU", "HDR", "SDR",
    "BIT", "FPS", "P", "K", "COM", "ORG", "NET", "CN", "JP", "JPN", "CHN",
    "SUB", "DUB", "LEAK", "GOAT", "APRIL", "JUNE", "JULY", "AUG", "AUGUST",
    "SEPT", "SEP", "OCT", "NOV", "DEC", "JAN", "FEB", "MAR", "MAY", "JUN",
    "PART", "VER", "V", "S", "E", "A", "B", "C", "D",
    "S01", "S02", "S03", "S04", "E01", "E02", "MIAA", "HDTV", "AMZN",
    "NF", "HULU", "FANZA", "MOODYZ", "S1", "IDEAPOCKET", "PRESTIGE",
    # 站点水印 / 无意义 token
    "SIS", "HJD", "KPXVS", "U3C3", "CARIB", "LLDV", "DEX", "VALANIFRONT",
    "WWW", "TZ", "AVI", "H264", "S2M", "AVIS2M", "XVID", "DIVX", "MPG",
    "FCP", "GOAT", "FULL", "HD", "NEW", "OLD",
}

# 站点水印/域名，先于番号提取剔除，避免 bbs2048 / kfa55 之类被误当番号
WATERMARK = re.compile(
    r"(?i)(?:\[[^\]]*bt[^\]]*\]|"                       # [BT-btt.com] [ThZu.Cc]
    r"(?:www\.)?(?:vr9080|bo99|9288\.pro|489155|4k2|gc2048|rh2048|fengniao\d*|"
    r"bbs?2048|big2048|fun2048|kfa55|nyap2p|thzu|bt-btt|btt|"
    r"sex8|uuj95|2048社区|hhd800|mmdv|dldss)\s*(?:\.(?:com|cc|org|net|tv|xyz|top|pro|vip))?"
    r"\s*@?)"
)

RESOLUTIONS = {"2160", "1440", "1080", "720", "576", "480", "540", "360", "240", "4320"}

# 常见英文词，出现在标题里时不是番号前缀
EN_WORDS = {
    "ATD", "THE", "AND", "FOR", "YOU", "ME", "MY", "HER", "HIS", "ITS", "OUR",
    "GIRL", "BOY", "WOMAN", "MAN", "LADY", "WIFE", "MOM", "DAD", "SON", "SEX",
    "COCK", "PUSSY", "CUM", "CUM", "LEGS", "FEET", "FOOT", "SHOE", "SHOES",
    "HEELS", "NYLON", "NYLONS", "MAID", "CLUB", "PARTY", "DREAM", "DOLL",
    "TEASE", "PREY", "HOST", "WISH", "TRUE", "SPY", "OTHER", "RULES", "SKIRT",
    "STATUE", "NIGHT", "MORE", "SECRET", "ANYONE", "GLOVES", "BOOTS", "WET",
    "BATTLE", "PLACE", "DAY", "IGNORE", "PUMPS", "ORGASM", "CAFE", "MOUTH",
    "COCK", "DICK", "FUCK", "FUCKING", "SLUT", "SLUTS", "BIG", "SHOT", "SUPER",
    "HOT", "WET", "SEXY", "ANGEL", "DEMON", "QUEEN", "KING", "MASK", "GAME",
    "HAWAII", "VACATION", "VIRTUAL", "ATK", "FINAL", "LOOP", "SOUND", "ORIGINAL",
    "SELECT", "BEST", "NEW", "OLD", "PART", "SIDE", "BACK", "TOP", "DOWN", "UP",
    "OUT", "IN", "ON", "OFF", "ALL", "ANY", "ONE", "TWO", "THREE", "FOUR",
    "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN", "FIRST", "LAST", "NEXT",
    "PERFECT", "BAD", "GOOD", "NICE", "CRAZY", "DIRTY", "LITTLE", "BIGGER",
    "BIGGEST", "DEEP", "HARD", "SOFT", "SLOW", "FAST", "LONG", "SHORT", "HIGH",
    "LOW", "MORE", "LESS", "JUST", "ONLY", "ALSO", "THAN", "THEN", "WITH",
    "WITHOUT", "FROM", "INTO", "OVER", "UNDER", "ABOUT", "AGAIN", "STILL",
}

MONTHS = {"JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP",
          "OCT", "NOV", "DEC", "APRIL", "JUNE", "JULY", "SEPT", "AUGUST",
          "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER", "JANUARY",
          "FEBRUARY", "MARCH"}


def log(*a):
    print(*a, flush=True)


def http(url, referer=None, timeout=25):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Accept-Language", "zh-CN,zh;q=0.9")
    req.add_header("Cookie", "age=verified; existmag=all; dv=1")
    if referer:
        req.add_header("Referer", referer)
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    with opener.open(req, timeout=timeout) as r:
        raw = r.read()
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


# ---------- 番号识别 ----------

def extract_candidates(text):
    """返回候选番号列表, 已按可信度排序"""
    t = WATERMARK.sub(" ", text.upper())
    raw = WATERMARK.sub(" ", text)
    t = t.replace("_", " ").replace("【", " ").replace("】", " ")
    raw = raw.replace("_", " ").replace("【", " ").replace("】", " ")
    t = re.sub(r"[\[\](){}【】]", " ", t)
    raw = re.sub(r"[\[\](){}【】]", " ", raw)
    out, seen = [], set()

    def push(c):
        if c and c not in seen:
            seen.add(c)
            out.append(c)

    # FC2
    for m in re.finditer(r"FC2[\s\-]*(?:PPV)?[\s\-]*(\d{5,8})", t):
        push("FC2-PPV-" + m.group(1))
        push("FC2-" + m.group(1))

    # 标准: 字母2-6 + 可选分隔 + 数字2-5
    for m in re.finditer(r"(?<![A-Z0-9])([A-Z]{2,6})([\s\-]?)(\d{2,5})([A-Z]{0,2})(?![A-Z0-9])", t):
        alpha, sep, num, suf = m.group(1), m.group(2), m.group(3), m.group(4)
        if alpha in BLOCK:
            continue
        if alpha in MONTHS and sep != "-":
            continue
        if re.fullmatch(r"(19|20)\d{2}", num):
            continue
        # 分辨率 / 位深 / 体积之类，不是番号
        if num in RESOLUTIONS:
            continue
        tail = t[m.end():m.end() + 1]
        if tail in ("P", "I") and len(alpha) <= 3 and len(num) <= 4:
            continue
        # 英文标题里的普通单词 (Pedal 2160 / Happy B-Day 01)
        if alpha in EN_WORDS and sep != "-":
            continue
        # 空格分隔：只认原文就是大写的 (SSNI 025)，小写词一律不认 (sperm 05)
        if sep == " ":
            raw_alpha = raw[m.start(1):m.end(1)]
            if raw_alpha != alpha:
                continue
            if not (3 <= len(alpha) <= 5 and 2 <= len(num) <= 4):
                continue
        # 尾缀 (IPX-149R / ABW-303C) 只在显式带分隔时认
        if suf and sep != "-":
            continue
        push(f"{alpha}-{num}")
        if len(num) > 3 and num.startswith("0"):
            push(f"{alpha}-{num.lstrip('0') or num}")
    # 纯字母数字连写 (annd126 / meyd00156 / bbtu023)
    for m in re.finditer(r"(?<![A-Z0-9])([A-Z]{3,6})(\d{3,5})(?![A-Z0-9])", t):
        alpha, num = m.group(1), m.group(2)
        if alpha in BLOCK or alpha in MONTHS or alpha in EN_WORDS:
            continue
        if num in RESOLUTIONS:
            continue
        if t[m.end():m.end() + 1] in ("P",):
            continue
        push(f"{alpha}-{num}")
        push(f"{alpha}-{num.lstrip('0') or num}")

    # 排序: 带分隔的优先, 且番号字母段长度 3-5 更可信
    def score(c):
        s = 0
        if "-" in c:
            s += 2
        if c.startswith("FC2"):
            s += 3
        if 3 <= len(re.split(r"-", c)[0]) <= 5:
            s += 1
        return -s
    return sorted(out, key=score)


def javbus_search(code):
    """返回 [(href, canonical_code)]"""
    variants = [code]
    if "-" in code and not code.startswith("FC2"):
        variants.append(code.replace("-", ""))
    html = None
    for v in variants:
        q = urllib.parse.quote(v)
        try:
            html = http(f"https://www.javbus.com/search/{q}/1")
            break
        except Exception as e:
            log(f"    [search {v} 无结果]")
            time.sleep(0.6)
    if not html:
        return []
    items = []
    for m in re.finditer(
            r'<a class="movie-box" href="([^"]+)"[\s\S]{0,800}?<date>([^<]*)</date>',
            html):
        href, c = m.group(1), m.group(2).strip()
        items.append((href, c))
    return items


def javbus_detail(href):
    html = http(href)
    d = {"url": href}
    m = re.search(r"<h3>\s*([^<]+?)\s*</h3>", html)
    d["title"] = m.group(1).strip() if m else ""
    m = re.search(r'class="bigImage"[^>]*href="([^"]+)"', html)
    d["cover"] = m.group(1) if m else ""
    if d["cover"].startswith("/"):
        d["cover"] = "https://www.javbus.com" + d["cover"]
    d["tags"] = list(dict.fromkeys(
        re.findall(r'href="https://www\.javbus\.com/genre/[^"]+"[^>]*>([^<]+)</a>', html)))
    m = re.search(r"var gid = (\d+);", html)
    d["gid"] = m.group(1) if m else ""
    m = re.search(r"var uc = (\d+);", html)
    d["uc"] = m.group(1) if m else "0"
    m = re.search(r"var img = '([^']*)'", html)
    d["img"] = m.group(1) if m else ""
    m = re.search(r'<span class="header">發行日期:</span>\s*<span[^>]*>([^<]*)</span>', html)
    d["date"] = m.group(1).strip() if m else ""
    m = re.search(r'<span class="header">長度:</span>\s*<span[^>]*>([^<]*)</span>', html)
    d["runtime"] = m.group(1).strip() if m else ""
    actors = re.findall(r'<a href="https://www\.javbus\.com/star/[^"]+"[^>]*>([^<]+)</a>', html)
    d["actors"] = list(dict.fromkeys(a.strip() for a in actors if a.strip()))
    d["studios"] = []
    m = re.search(r'<a href="https://www\.javbus\.com/studio/[^"]+"[^>]*>([^<]+)</a>', html)
    if m:
        d["studios"] = [m.group(1).strip()]
    d["magnets"] = []
    if d["gid"]:
        au = ("https://www.javbus.com/ajax/uncledatoolsbyajax.php?lang=zh"
              f"&gid={d['gid']}&img={urllib.parse.quote(d['img'])}&uc={d['uc']}&floor=1")
        try:
            aj = http(au, referer=href)
            for mm in re.finditer(
                    r"<tr[^>]*>[\s\S]*?magnet:\?xt=urn:btih:([A-Za-z0-9]+)[\s\S]*?<a[^>]*>\s*([^<]*)\s*</a>[\s\S]*?</tr>",
                    aj):
                d["magnets"].append("magnet:?xt=urn:btih:" + mm.group(1))
            if not d["magnets"]:
                for mm in re.finditer(r"magnet:\?xt=urn:btih:([A-Za-z0-9]+)", aj):
                    d["magnets"].append("magnet:?xt=urn:btih:" + mm.group(1))
        except Exception as e:
            log("    [magnet err]", e)
    return d


def download(url, path):
    req = urllib.request.Request(url)
    req.add_header("User-Agent", UA)
    req.add_header("Referer", "https://www.javbus.com/")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    with opener.open(req, timeout=60) as r:
        data = r.read()
    if len(data) < 1024:
        raise RuntimeError("cover too small")
    with open(path, "wb") as f:
        f.write(data)
    return len(data)


def norm(code):
    return re.sub(r"[^A-Z0-9]", "", code.upper())


# ---------- 主流程 ----------

def scan_items(limit=None, only_single=True):
    """扫描 BASE 下的顶层目录, 返回可处理项"""
    if not os.path.isdir(BASE):
        log("BASE 不存在:", BASE)
        return []
    items = []
    for name in sorted(os.listdir(BASE)):
        p = os.path.join(BASE, name)
        if not os.path.isdir(p):
            continue
        if name.startswith("_") or name.startswith("【未整理") or name == "未整理":
            continue
        vids = []
        for root, dirs, files in os.walk(p):
            for f in files:
                if os.path.splitext(f)[1].lower() in VIDEO_EXT:
                    fp = os.path.join(root, f)
                    try:
                        if os.path.getsize(fp) < 50 * 1024 * 1024:
                            continue
                    except OSError:
                        continue
                    vids.append(fp)
        if not vids:
            continue
        if only_single and len(vids) != 1:
            continue
        items.append({"dir": p, "name": name, "videos": vids})
    return items[:limit] if limit else items


def load_progress():
    done = {}
    if os.path.exists(PROGRESS):
        with open(PROGRESS, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                    done[r["dir"]] = r
                except Exception:
                    pass
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--all", action="store_true", help="包含多视频目录")
    ap.add_argument("--random", action="store_true", help="随机抽样")
    args = ap.parse_args()

    items = scan_items(args.limit or None, only_single=not args.all)
    if args.random:
        import random
        random.seed(20261204)
        allitems = scan_items(None, only_single=not args.all)
        random.shuffle(allitems)
        items = allitems[: (args.limit or 50)]
    log(f"待处理目录: {len(items)}")
    done = load_progress()
    done_codes = {norm(r["code"]) for r in done.values() if r.get("code")}
    todo = [it for it in items
            if it["dir"] not in done and norm(os.path.basename(it["dir"])) not in done_codes]
    log(f"未处理: {len(todo)}")

    stat = {"ok": 0, "fail": 0}
    for i, it in enumerate(todo, 1):
        d, name, vids = it["dir"], it["name"], it["videos"]
        log(f"\n[{i}/{len(todo)}] {name}")
        cands = extract_candidates(name + " " + os.path.basename(vids[0]))
        log("  候选:", cands[:6])
        rec = {"dir": d, "name": name, "code": "", "status": "", "video": vids[0]}
        hit = None
        for c in cands[:4]:
            res = javbus_search(c)
            if not res:
                time.sleep(1.2)
                continue
            nc = norm(c)
            for href, canon in res:
                if norm(canon) == nc or norm(canon).replace("PPV", "") == nc.replace("PPV", ""):
                    hit = (href, canon)
                    break
            if hit:
                break
            time.sleep(1.2)

        if not hit:
            rec["status"] = "unmatched"
            log("  -> 未命中, 归入 _未整理")
            stat["fail"] += 1
            if args.dry_run:
                time.sleep(1.2)
                continue
            os.makedirs(UNSORTED, exist_ok=True)
            tgt = os.path.join(UNSORTED, name)
            if not os.path.exists(tgt):
                shutil.move(d, tgt)
                with open(ROLLBACK, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"from": d, "to": tgt}, ensure_ascii=False) + "\n")
            rec["moved_to"] = tgt
            with open(PROGRESS, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            time.sleep(2)
            continue

        href, canon = hit
        code = canon.strip()
        log("  命中:", code, href)
        try:
            det = javbus_detail(href)
        except Exception as e:
            log("  详情失败:", e)
            det = {"title": "", "tags": [], "cover": "", "magnets": []}
            rec["status"] = "detail_error"
        time.sleep(1.5)

        rec.update({"code": code, "url": href, "title": det.get("title", ""),
                    "tags": det.get("tags", []), "actors": det.get("actors", []),
                    "date": det.get("date", ""), "cover": det.get("cover", ""),
                    "magnets": det.get("magnets", [])})
        if rec["status"] != "detail_error":
            rec["status"] = "ok"
        stat["ok"] += 1

        if args.dry_run:
            log(f"  [dry] 将改名为 {code}, 标签 {len(rec['tags'])}, 磁力 {len(rec['magnets'])}")
            continue

        # 改名 + 落盘
        safe_code = re.sub(r'[\\/:*?"<>|]', "_", code)
        tgt = os.path.join(BASE, safe_code)
        n = 2
        while os.path.exists(tgt) and os.path.normcase(os.path.abspath(tgt)) != os.path.normcase(os.path.abspath(d)):
            tgt = os.path.join(BASE, f"{safe_code} ({n})")
            n += 1
        try:
            if os.path.normcase(os.path.abspath(tgt)) != os.path.normcase(os.path.abspath(d)):
                os.rename(d, tgt)
                with open(ROLLBACK, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"from": d, "to": tgt}, ensure_ascii=False) + "\n")
            rec["moved_to"] = tgt
        except Exception as e:
            log("  改名失败:", e)
            rec["status"] = "rename_error"
            tgt = d

        # 封面
        cov = os.path.join(tgt, "cover.jpg")
        if det.get("cover") and not os.path.exists(cov):
            try:
                sz = download(det["cover"], cov)
                log("  封面 OK", round(sz / 1024), "KB")
            except Exception as e:
                log("  封面失败:", e)

        # 磁力
        mtxt = os.path.join(tgt, "磁力.txt")
        if rec["magnets"]:
            with open(mtxt, "w", encoding="utf-8") as f:
                f.write(f"{code}  {det.get('title','')}\n")
                f.write("标签: " + " / ".join(det.get("tags", [])) + "\n")
                f.write("演员: " + " / ".join(det.get("actors", [])) + "\n")
                f.write(f"来源: {href}\n\n")
                f.write(rec["magnets"][0] + "\n")

        with open(PROGRESS, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        time.sleep(2)

    log(f"\n完成: 命中 {stat['ok']}, 未命中 {stat['fail']}")


if __name__ == "__main__":
    main()
