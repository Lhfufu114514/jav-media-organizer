#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验已整理条目: 若视频文件名里能读出更可信的番号, 自动纠正"""
import json
import os
import re
import time

import av_scrape as A

PROG = os.path.join(A.HERE, "progress.jsonl")
BACKUP = os.path.join(A.HERE, "progress_backup.jsonl")


def load():
    rows = []
    with open(PROG, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def save(rows):
    if not os.path.exists(BACKUP):
        import shutil
        shutil.copy2(PROG, BACKUP)
    with open(PROG, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    rows = load()
    fixed = 0
    for r in rows:
        if r.get("status") != "ok":
            continue
        d = r.get("moved_to") or r.get("dir")
        if not os.path.isdir(d):
            continue
        vids = [f for f in os.listdir(d) if os.path.splitext(f)[1].lower() in A.VIDEO_EXT]
        if not vids:
            continue
        cands = [c for c in A.extract_candidates(vids[0]) if A.norm(c) != A.norm(r["code"])]
        hit = None
        for c in cands[:3]:
            for href, canon in A.javbus_search(c):
                if A.norm(canon) == A.norm(c):
                    hit = (href, canon)
                    break
            time.sleep(1.0)
            if hit:
                break
        if not hit:
            continue
        href, canon = hit
        print(f"[纠正] {r['code']} -> {canon}   ({os.path.basename(d)})")
        det = A.javbus_detail(href)
        time.sleep(1.2)
        tgt = os.path.join(A.BASE, re.sub(r'[\\/:*?"<>|]', "_", canon))
        n = 2
        while os.path.exists(tgt) and os.path.normcase(tgt) != os.path.normcase(d):
            tgt = os.path.join(A.BASE, f"{canon} ({n})")
            n += 1
        try:
            if os.path.normcase(os.path.abspath(tgt)) != os.path.normcase(os.path.abspath(d)):
                os.rename(d, tgt)
        except Exception as e:
            print("   改名失败", e)
            continue
        cov = os.path.join(tgt, "cover.jpg")
        if det.get("cover"):
            try:
                A.download(det["cover"], cov)
            except Exception as e:
                print("   封面失败", e)
        if det.get("magnets"):
            with open(os.path.join(tgt, "磁力.txt"), "w", encoding="utf-8") as f:
                f.write(f"{canon}  {det.get('title','')}\n")
                f.write("标签: " + " / ".join(det.get("tags", [])) + "\n")
                f.write("演员: " + " / ".join(det.get("actors", [])) + "\n")
                f.write(f"来源: {href}\n\n")
                f.write(det["magnets"][0] + "\n")
        r.update({"code": canon, "url": href, "title": det.get("title", ""),
                  "tags": det.get("tags", []), "actors": det.get("actors", []),
                  "date": det.get("date", ""), "cover": det.get("cover", ""),
                  "magnets": det.get("magnets", []), "moved_to": tgt,
                  "video": os.path.join(tgt, os.path.basename(r["video"]))
                  if r.get("video") else ""})
        fixed += 1
        time.sleep(1.0)
    save(rows)
    print("纠正条数:", fixed)


if __name__ == "__main__":
    main()
