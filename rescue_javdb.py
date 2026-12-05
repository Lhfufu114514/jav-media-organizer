# -*- coding: utf-8 -*-
"""用 JavDB 补漏：把 _未整理 里能被 JavDB 命中的文件整理成番号目录。
产物与 javbus 那批一致：<番号>/{视频, cover.jpg, 磁力.txt, movie.nfo, poster.jpg, folder.jpg}
用法: python rescue_javdb.py --dry-run --limit 5
      python rescue_javdb.py
"""
import argparse
import json
import os
import re
import shutil
import sys
import time

import av_meta
import javdb
from av_scrape import download

from config import AV_BASE
UNS = os.path.join(AV_BASE, "_未整理")
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "progress_javdb.jsonl")
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".wmv", ".rmvb", ".mov", ".ts", ".m2ts",
             ".mpg", ".mpeg", ".flv", ".iso", ".f4v", ".webm"}
RX_FC2 = re.compile(r"(?i)fc2[\s\-_]*(?:ppv)?[\s\-_]*(\d{5,9})")
RX_CODE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2,6})[\s\-](\d{2,5})(?!\d)")


def load_done():
    done = set()
    if os.path.exists(LOG):
        for line in open(LOG, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("status") == "ok":
                dest = r.get("moved_to") or ""
                # 目录真的存在才算做过，防止 dry-run / 中途失败被误判为已完成
                if dest and os.path.isdir(dest):
                    done.add(r.get("code", ""))
    return done


def log(rec):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def candidates():
    seen = set()
    for root, _dirs, files in os.walk(UNS):
        for f in files:
            if os.path.splitext(f)[1].lower() not in VIDEO_EXT:
                continue
            p = os.path.join(root, f)
            m = RX_FC2.search(f)
            if m:
                code = "FC2-PPV-" + m.group(1)
            else:
                m = RX_CODE.search(f)
                if not m:
                    continue
                code = "%s-%s" % (m.group(1).upper(), m.group(2))
            if code in seen:
                continue
            seen.add(code)
            yield p, code


def make_dir(code, video, d, dry=False):
    folder = code.upper()
    dest = os.path.join(AV_BASE, folder)
    if dry:
        return dest
    os.makedirs(dest, exist_ok=True)
    ext = os.path.splitext(video)[1].lower()
    target = os.path.join(dest, folder + ext)
    if not os.path.exists(target):
        try:
            os.rename(video, target)
        except OSError:
            shutil.move(video, target)
    # 封面
    cover = os.path.join(dest, "cover.jpg")
    if d.get("cover") and not (os.path.exists(cover) and os.path.getsize(cover) > 5000):
        try:
            download(d["cover"], cover)
            if os.path.getsize(cover) < 5000:
                os.remove(cover)
        except Exception:
            pass
    # 磁力
    mag = os.path.join(dest, "磁力.txt")
    if d.get("magnets"):
        with open(mag, "w", encoding="utf-8") as f:
            f.write("\n".join(d["magnets"][:3]) + "\n")
    # nfo
    rec = {"title": d.get("title", ""), "tags": d.get("tags", []),
           "actors": d.get("actors", []), "url": d.get("url", ""),
           "magnets": d.get("magnets", [])}
    with open(os.path.join(dest, "movie.nfo"), "w", encoding="utf-8") as f:
        f.write(av_meta.build_nfo(folder, rec))
    # poster / folder（硬链接省空间）
    if os.path.exists(cover):
        for alias in ("poster.jpg", "folder.jpg"):
            ap = os.path.join(dest, alias)
            if os.path.exists(ap):
                continue
            try:
                os.link(cover, ap)
            except OSError:
                try:
                    shutil.copyfile(cover, ap)
                except OSError:
                    pass
    return dest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=1.0)
    a = ap.parse_args()

    done = load_done()
    ok = miss = skip = 0
    n = 0
    for path, code in candidates():
        if code in done:
            skip += 1
            continue
        n += 1
        if a.limit and n > a.limit:
            break
        size = os.path.getsize(path) / 1024 ** 3
        try:
            d = javdb.find(code)
        except Exception as e:
            print(f"[ERR] {code} {e}", flush=True)
            time.sleep(3)
            continue
        if not d:
            miss += 1
            if not a.dry_run:
                log({"code": code, "src": path, "status": "miss"})
            print(f"[--] {code}  JavDB 无", flush=True)
        else:
            if not a.dry_run:
                dest = make_dir(code, path, d, dry=False)
            else:
                dest = os.path.join(AV_BASE, code.upper())
            ok += 1
            if not a.dry_run:
                log({"code": code, "src": path, "status": "ok",
                 "title": d.get("title", ""), "tags": d.get("tags", []),
                 "actors": d.get("actors", []), "cover": d.get("cover", ""),
                 "magnets": d.get("magnets", [])[:3], "moved_to": dest})
            print(f"[OK] {code}  {size:.1f}GB  {d.get('title','')[:40]}", flush=True)
        time.sleep(a.sleep)
    print(f"完成: 命中 {ok} / 未命中 {miss} / 已处理跳过 {skip}", flush=True)


if __name__ == "__main__":
    main()
