# -*- coding: utf-8 -*-
"""给已整理的番号目录补 poster.jpg + movie.nfo（Jellyfin/Emby/Kodi 可直接读）。
幂等：已存在则跳过，--force 覆盖。
用法: python av_meta.py [--dry-run] [--force] [--limit N]
"""
import argparse
import json
import os
import re
import shutil
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
from config import AV_BASE as BASE
CODE_RE = re.compile(r"^[A-Z0-9]+-\d+( \(\d+\))?$")


def load_meta():
    """合并两份进度记录，code -> 元数据（有 title 的优先）。"""
    meta = {}
    for fn in ("progress.jsonl", "progress_files.jsonl"):
        p = os.path.join(HERE, fn)
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if r.get("status") != "ok":
                    continue
                code = (r.get("code") or "").strip().upper()
                if not code:
                    continue
                old = meta.get(code)
                if old and old.get("title") and not r.get("title"):
                    continue
                meta[code] = r
    return meta


def build_nfo(code, rec):
    title = (rec.get("title") or "").strip() or code
    tags = [t for t in (rec.get("tags") or []) if t]
    actors = [a for a in (rec.get("actors") or []) if a]
    url = (rec.get("url") or "").strip()
    magnets = rec.get("magnets") or []
    lines = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', "<movie>"]
    lines.append("  <title>%s</title>" % escape(title))
    lines.append("  <originaltitle>%s</originaltitle>" % escape(title))
    lines.append("  <sorttitle>%s</sorttitle>" % escape(code))
    lines.append("  <plot>%s</plot>" % escape(title))
    lines.append("  <lockdata>true</lockdata>")
    for t in tags:
        lines.append("  <genre>%s</genre>" % escape(t))
    for a in actors:
        lines.append("  <actor><name>%s</name><type>Actor</type></actor>" % escape(a))
    lines.append('  <uniqueid type="javbus" default="true">%s</uniqueid>' % escape(code))
    if url:
        lines.append("  <website>%s</website>" % escape(url))
    if magnets:
        lines.append("  <trailer>%s</trailer>" % escape(magnets[0]))
    lines.append("  <thumb>poster.jpg</thumb>")
    lines.append("</movie>")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    meta = load_meta()
    dirs = [d for d in os.listdir(BASE)
            if os.path.isdir(os.path.join(BASE, d)) and CODE_RE.match(d)]
    dirs.sort()
    made_p = made_n = skip = nocover = 0
    for name in dirs:
        if a.limit and made_n + made_p >= a.limit:
            break
        d = os.path.join(BASE, name)
        code = name.split(" ")[0].upper()
        rec = meta.get(code)
        cover = os.path.join(d, "cover.jpg")
        poster = os.path.join(d, "poster.jpg")
        nfo = os.path.join(d, "movie.nfo")

        if not os.path.exists(cover):
            nocover += 1
        else:
            for alias in (poster, os.path.join(d, "folder.jpg")):
                if os.path.exists(alias) and not a.force:
                    continue
                if a.dry_run:
                    made_p += 1
                    continue
                if os.path.exists(alias):
                    os.remove(alias)
                try:
                    os.link(cover, alias)          # 同盘硬链接，不占额外空间
                except OSError:
                    shutil.copyfile(cover, alias)  # 跨盘时退回复制
                made_p += 1

        if rec and (not os.path.exists(nfo) or a.force):
            if not a.dry_run:
                with open(nfo, "w", encoding="utf-8", newline="\n") as f:
                    f.write(build_nfo(code, rec))
            made_n += 1
        elif not rec:
            skip += 1
    print("番号目录 %d | 写 poster %d | 写 nfo %d | 无元数据跳过 %d | 无封面 %d%s"
          % (len(dirs), made_p, made_n, skip, nocover, "（预演）" if a.dry_run else ""))


if __name__ == "__main__":
    main()
