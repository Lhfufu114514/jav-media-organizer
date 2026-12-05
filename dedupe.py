# -*- coding: utf-8 -*-
"""按哈希查重：先按体积分组，再对同体积的算"首尾各 4MB + 体积"快哈希，
仍有歧义的算全文件 MD5。每组保留一份，其余移到 E:\\学习资料\\_重复。

用法: python dedupe.py --dry-run
      python dedupe.py --apply
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys

from config import AV_BASE
QUAR = os.path.join(AV_BASE, "_重复")
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".wmv", ".rmvb", ".mov", ".ts", ".m2ts",
             ".mpg", ".mpeg", ".flv", ".f4v", ".webm"}
CODE_RE = re.compile(r"^(?:FC2-PPV-\d+|[A-Z0-9]+(?:-[A-Z]+)*-\d+)(?: \(\d+\))?$")
CHUNK = 4 * 1024 * 1024


def walk_videos():
    for root, dirs, files in os.walk(AV_BASE):
        dirs[:] = [d for d in dirs if d not in ("_重复",)]
        for f in files:
            if os.path.splitext(f)[1].lower() in VIDEO_EXT:
                yield os.path.join(root, f)


def quick_hash(path, size):
    h = hashlib.md5()
    with open(path, "rb") as fp:
        h.update(fp.read(CHUNK))
        if size > CHUNK * 2:
            fp.seek(-CHUNK, os.SEEK_END)
            h.update(fp.read(CHUNK))
    h.update(str(size).encode())
    return h.hexdigest()


def full_hash(path):
    h = hashlib.md5()
    with open(path, "rb") as fp:
        while True:
            b = fp.read(8 * 1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def rank(path):
    """保留优先级：番号目录里的 > 名字短的 > 路径短的"""
    parent = os.path.basename(os.path.dirname(path))
    in_code = 1 if CODE_RE.match(parent) else 0
    name = os.path.basename(path)
    junk = len(re.findall(r"[@\[\]（）()【】]", name))
    return (-in_code, junk, len(name), len(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    by_size = {}
    n = 0
    for p in walk_videos():
        try:
            s = os.path.getsize(p)
        except OSError:
            continue
        n += 1
        by_size.setdefault(s, []).append(p)
    cand = {s: v for s, v in by_size.items() if len(v) > 1}
    print(f"扫描视频 {n} 个，体积重复组 {len(cand)} 组", flush=True)

    groups = []
    for s, paths in cand.items():
        by_q = {}
        for p in paths:
            try:
                q = quick_hash(p, s)
            except OSError:
                continue
            by_q.setdefault(q, []).append(p)
        for q, ps in by_q.items():
            if len(ps) < 2:
                continue
            by_f = {}
            for p in ps:
                try:
                    by_f.setdefault(full_hash(p), []).append(p)
                except OSError:
                    continue
            for h, fp in by_f.items():
                if len(fp) > 1:
                    groups.append({"size": s, "md5": h, "files": fp})

    total_extra = 0
    plan = []
    for g in groups:
        files = sorted(g["files"], key=rank)
        keep, drop = files[0], files[1:]
        total_extra += g["size"] * len(drop)
        plan.append({"keep": keep, "drop": drop, "size": g["size"]})
        print(f"[{g['size']/1024**3:.2f}GB] 留 {os.path.basename(keep)}  删 {len(drop)} 份", flush=True)

    print(f"重复组 {len(plan)}，可回收 {total_extra/1024**3:.1f} GB", flush=True)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dup_report.json"),
              "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)

    if not a.apply:
        print("（dry-run，未改动文件）", flush=True)
        return

    os.makedirs(QUAR, exist_ok=True)
    moved = 0
    for item in plan:
        for p in item["drop"]:
            rel = os.path.relpath(p, AV_BASE)
            dest = os.path.join(QUAR, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            base, ext = os.path.splitext(dest)
            i = 1
            while os.path.exists(dest):
                dest = f"{base}_{i}{ext}"
                i += 1
            try:
                shutil.move(p, dest)
                moved += 1
            except OSError as e:
                print("移动失败", p, e, flush=True)
    print(f"已移入 {QUAR}：{moved} 个文件，回收 {total_extra/1024**3:.1f} GB", flush=True)


if __name__ == "__main__":
    main()
