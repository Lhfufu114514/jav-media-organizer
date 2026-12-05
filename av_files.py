# -*- coding: utf-8 -*-
"""按"单个视频文件"粒度整理：多视频目录 / 平铺大目录逐个识别。
命中 -> E:\学习资料\<番号>\ (视频 + cover.jpg + 磁力.txt)
未命中 -> E:\学习资料\_未整理\<原目录名>\<原文件名>
"""
import os
import re
import sys
import json
import time
import shutil
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import av_scrape as A

BASE = A.BASE
UNSORTED = A.UNSORTED
PROGRESS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "progress_files.jsonl")

CODE_DIR = re.compile(r"^[A-Z0-9]+-\d+$")


def log(*a):
    print(*a, flush=True)


def safe(name):
    return re.sub(r'[\\/:*?"<>|]', "_", name)


def already(code):
    p = os.path.join(BASE, safe(code))
    if not os.path.isdir(p):
        return False
    return os.path.exists(os.path.join(p, "cover.jpg")) or any(
        f.lower().endswith(tuple(A.VIDEO_EXT)) for f in os.listdir(p))


def load_done():
    done = set()
    if os.path.exists(PROGRESS):
        for line in open(PROGRESS, encoding="utf-8"):
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("status") == "ok" and r.get("code"):
                done.add(A.norm(r["code"]))
    # 已存在的番号目录也算处理过
    if os.path.isdir(BASE):
        for n in os.listdir(BASE):
            if CODE_DIR.match(n):
                done.add(A.norm(n))
    return done


def collect(folders):
    """folders: None=全部顶层目录下的视频文件；或指定目录列表"""
    out = []
    roots = []
    if folders:
        roots = folders
    else:
        for n in sorted(os.listdir(BASE)):
            p = os.path.join(BASE, n)
            if not os.path.isdir(p):
                continue
            if n.startswith("_") or n.startswith("【未整理"):
                continue
            if CODE_DIR.match(n):
                continue
            roots.append(p)
    for root_dir in roots:
        for root, dirs, files in os.walk(root_dir):
            for f in files:
                if os.path.splitext(f)[1].lower() not in A.VIDEO_EXT:
                    continue
                fp = os.path.join(root, f)
                try:
                    if os.path.getsize(fp) < 50 * 1024 * 1024:
                        continue
                except OSError:
                    continue
                out.append(fp)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--folder", action="append", default=[])
    ap.add_argument("--no-move-unmatched", action="store_true")
    args = ap.parse_args()

    files = collect(args.folder or None)
    log(f"扫描到视频文件: {len(files)}")
    done = load_done()
    log(f"已整理番号: {len(done)}")

    stat = {"ok": 0, "fail": 0, "skip": 0, "dup": 0}
    n = 0
    for fp in files:
        cands = A.extract_candidates(os.path.basename(fp))
        if not cands:
            stat["fail"] += 1
            if not args.no_move_unmatched and not args.dry_run:
                parent = os.path.basename(os.path.dirname(fp))
                tgt_dir = os.path.join(UNSORTED, parent)
                os.makedirs(tgt_dir, exist_ok=True)
                tgt = os.path.join(tgt_dir, os.path.basename(fp))
                if not os.path.exists(tgt):
                    try:
                        shutil.move(fp, tgt)
                    except Exception as e:
                        log("  移动失败:", e)
            continue
        nc = A.norm(cands[0])
        if nc in done:
            # 同番号已有目录：一个番号只留一个视频，多余的收进 _重复
            stat["skip"] += 1
            if not args.dry_run:
                dup_dir = os.path.join(BASE, "_重复", os.path.basename(os.path.dirname(fp)))
                try:
                    os.makedirs(dup_dir, exist_ok=True)
                    tgt = os.path.join(dup_dir, os.path.basename(fp))
                    if not os.path.exists(tgt):
                        shutil.move(fp, tgt)
                except Exception as e:
                    log("  重复移动失败:", e)
            continue
        n += 1
        log(f"\n[{n}] {os.path.basename(fp)}  候选 {cands[:4]}")

        hit = None
        for c in cands[:4]:
            res = A.javbus_search(c)
            if res:
                for href, canon in res:
                    if A.norm(canon) == A.norm(c):
                        hit = (href, canon)
                        break
            if hit:
                break
            time.sleep(1.0)

        if not hit:
            stat["fail"] += 1
            log("  -> 未命中")
            if not args.no_move_unmatched and not args.dry_run:
                parent = os.path.basename(os.path.dirname(fp))
                tgt_dir = os.path.join(UNSORTED, parent)
                os.makedirs(tgt_dir, exist_ok=True)
                tgt = os.path.join(tgt_dir, os.path.basename(fp))
                if not os.path.exists(tgt):
                    try:
                        shutil.move(fp, tgt)
                    except Exception as e:
                        log("  移动失败:", e)
            time.sleep(1.5)
            continue

        href, code = hit
        code = code.strip()
        log("  命中:", code)
        try:
            det = A.javbus_detail(href)
        except Exception as e:
            log("  详情失败:", e)
            det = {}
        time.sleep(1.0)

        if args.dry_run:
            log(f"  [dry] -> {code}  标签{len(det.get('tags', []))} 磁力{len(det.get('magnets', []))}")
            done.add(A.norm(code))
            continue

        tgt = os.path.join(BASE, safe(code))
        k = 2
        while os.path.exists(tgt):
            tgt = os.path.join(BASE, f"{safe(code)} ({k})")
            k += 1
        try:
            os.makedirs(tgt, exist_ok=True)
            dst = os.path.join(tgt, os.path.basename(fp))
            shutil.move(fp, dst)
        except Exception as e:
            log("  移动失败:", e)
            stat["fail"] += 1
            continue

        cov = os.path.join(tgt, "cover.jpg")
        if det.get("cover") and not os.path.exists(cov):
            try:
                A.download(det["cover"], cov)
            except Exception as e:
                log("  封面失败:", e)

        mtxt = os.path.join(tgt, "磁力.txt")
        with open(mtxt, "w", encoding="utf-8") as f:
            f.write(f"{code}  {det.get('title','')}\n")
            f.write("标签: " + " / ".join(det.get("tags", [])) + "\n")
            f.write("演员: " + " / ".join(det.get("actors", [])) + "\n")
            f.write(f"来源: {href}\n\n")
            for m in det.get("magnets", [])[:3]:
                f.write(m + "\n")

        rec = {"code": code, "src": fp, "status": "ok", "title": det.get("title", ""),
               "tags": det.get("tags", []), "actors": det.get("actors", []),
               "cover": det.get("cover", ""), "magnets": det.get("magnets", [])[:3],
               "moved_to": tgt}
        with open(PROGRESS, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        done.add(A.norm(code))
        stat["ok"] += 1
        time.sleep(1.5)

        if args.limit and n >= args.limit:
            break

    log(f"\n完成: 命中 {stat['ok']} 跳过(已存在) {stat['skip']} 未命中 {stat['fail']}")


if __name__ == "__main__":
    main()
