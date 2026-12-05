#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""汇总 AV + 番剧 -> E:\\媒体库索引\\data.js"""
import json
import os
import re
import time

HERE = os.path.dirname(os.path.abspath(__file__))
from config import AV_BASE
from config import ANIME_BASE
OUT_DIR = r"E:\媒体库索引"
VIDEO_EXT = {".mp4", ".mkv", ".avi", ".wmv", ".ts", ".mov", ".m4v", ".rmvb", ".flv"}

# 番剧主标签白名单 (用于筛选栏置顶)
GENRE = ["战斗", "奇幻", "科幻", "机战", "战争", "热血", "悬疑", "猎奇", "病娇",
         "后宫", "卖肉", "肉番", "百合", "恋爱", "校园", "魔法", "特摄", "漫画改",
         "轻小说改", "游戏改", "剧场版", "OVA", "OAD", "网络剧", "日剧", "电视剧",
         "搞笑", "日常", "治愈", "音乐", "运动", "偶像", "萝莉", "御姐", "致郁",
         "悬疑推理", "动作", "少年jump", "JUMP", "国漫", "3D"]


def load_json(name, default=None):
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def multi_episode_names(names):
    """把 01 02 03... 收成 '01-24 (24话)'"""
    return f"{len(names)} 个文件"


def _load_progress_records():
    """读取目录级与文件级两份进度记录，按番号合并（后者覆盖前者）"""
    merged = {}
    for fn in ("progress.jsonl", "progress_files.jsonl", "progress_javdb.jsonl"):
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
                except Exception:
                    continue
                code = (r.get("code") or "").strip()
                if not code:
                    continue
                key = code.upper()
                if key in merged and not r.get("title") and merged[key].get("title"):
                    continue  # 别让空记录覆盖有元数据的
                merged[key] = r
    return merged


# 普通番号 IPX-236 / FC2 的 FC2-PPV-1783706 / HEYZO-1234；允许 (2) 这种重名后缀
CODE_RE = re.compile(r"^(?:FC2-PPV-\d+|[A-Z0-9]+(?:-[A-Z]+)*-\d+)(?: \(\d+\))?$")


def build_av():
    """以磁盘上的番号目录为准建索引，元数据从进度记录补齐"""
    meta = _load_progress_records()
    out = []
    if not os.path.isdir(AV_BASE):
        return out
    for name in sorted(os.listdir(AV_BASE)):
        d = os.path.join(AV_BASE, name)
        if not os.path.isdir(d) or not CODE_RE.match(name):
            continue
        video, size = "", 0
        for f in os.listdir(d):
            fp = os.path.join(d, f)
            if os.path.splitext(f)[1].lower() in VIDEO_EXT and os.path.isfile(fp):
                try:
                    sz = os.path.getsize(fp)
                except OSError:
                    sz = 0
                if sz > size:
                    video, size = fp, sz
        cover = os.path.join(d, "cover.jpg")
        code = re.sub(r"\s*\(\d+\)$", "", name)
        r = meta.get(code.upper(), {})
        out.append({
            "code": code,
            "title": r.get("title", ""),
            "tags": r.get("tags", []),
            "actors": r.get("actors", []),
            "date": r.get("date", ""),
            "url": r.get("url", ""),
            "magnet": (r.get("magnets") or [""])[0],
            "n_magnet": len(r.get("magnets") or []),
            "dir": d,
            "video": video,
            "cover": cover if os.path.exists(cover) else "",
            "size": size,
            "status": "ok" if video else "",
        })
    return out


def build_anime():
    raw = load_json("anime_raw.json", [])
    moe = {m["folder"]: m for m in (load_json("moe_cats.json", []) or [])}
    out = []
    for entry in raw:
        folder = entry["folder"]
        full = os.path.join(ANIME_BASE, folder)
        if not os.path.isdir(full):
            # 目录名可能有细微出入, 用最长公共前缀兜底
            best, bestn = None, 0
            for cand in os.listdir(ANIME_BASE):
                cp = os.path.commonprefix([cand, folder])
                if len(cp) > bestn:
                    best, bestn = cand, len(cp)
            if best and bestn >= 15:
                full = os.path.join(ANIME_BASE, best)
                folder = best
        eps = []
        if os.path.isdir(full):
            for root, dirs, files in os.walk(full):
                for fn in files:
                    if os.path.splitext(fn)[1].lower() in VIDEO_EXT:
                        fp = os.path.join(root, fn)
                        try:
                            sz = os.path.getsize(fp)
                        except OSError:
                            sz = 0
                        eps.append({"name": fn, "path": fp, "size": sz,
                                    "rel": os.path.relpath(fp, full)})
        eps.sort(key=lambda x: x["rel"].lower())
        subs = entry.get("subjects", [])
        main = subs[0] if subs else {}
        tags = []
        for s in subs:
            for t in s.get("tags", []):
                if t not in tags:
                    tags.append(t)
        mcats = (moe.get(folder) or {}).get("cats", []) or []
        genres = [t for t in tags if t in GENRE]
        for c in mcats:
            if c in GENRE and c not in genres:
                genres.append(c)
        sid = main.get("id")
        local_cover = os.path.join(OUT_DIR, "covers", f"{sid}.jpg") if sid else ""
        if local_cover and os.path.exists(local_cover):
            cover = local_cover
        else:
            cover = main.get("cover", "")
        out.append({
            "folder": folder,
            "title": main.get("name_cn") or main.get("name") or folder,
            "title_jp": main.get("name", ""),
            "title_cn": main.get("name_cn", ""),
            "cover": cover,
            "date": main.get("date", ""),
            "rating": main.get("rating"),
            "platform": main.get("platform", ""),
            "summary": main.get("summary", ""),
            "bgm_url": f"https://bgm.tv/subject/{main.get('id')}" if main.get("id") else "",
            "subjects": [{"id": s.get("id"), "name": s.get("name_cn") or s.get("name"),
                          "date": s.get("date"), "rating": s.get("rating"),
                          "url": f"https://bgm.tv/subject/{s.get('id')}"} for s in subs],
            "tags": tags,
            "genres": genres,
            "moe_cats": mcats,
            "dir": full,
            "episodes": eps,
            "n_ep": len(eps),
            "size": sum(e["size"] for e in eps),
        })
    # 顶层散装视频 (美景之屋等)
    loose = []
    if os.path.isdir(ANIME_BASE):
        for fn in os.listdir(ANIME_BASE):
            fp = os.path.join(ANIME_BASE, fn)
            if os.path.isfile(fp) and os.path.splitext(fn)[1].lower() in VIDEO_EXT:
                loose.append({"name": fn, "path": fp, "size": os.path.getsize(fp)})
    for lf in loose:
        out.append({
            "folder": lf["name"], "title": os.path.splitext(lf["name"])[0],
            "title_jp": "", "title_cn": "", "cover": "", "date": "", "rating": None,
            "platform": "散装", "summary": "", "bgm_url": "", "subjects": [],
            "tags": [], "genres": [], "moe_cats": [], "dir": os.path.dirname(lf["path"]),
            "episodes": [{"name": lf["name"], "path": lf["path"], "size": lf["size"], "rel": lf["name"]}],
            "n_ep": 1, "size": lf["size"],
        })
    return out, loose


def build_unsorted():
    """扫描 _未整理，按“文件”粒度出一张卡，标签从文件名里抽"""
    import title_tags as T
    root = os.path.join(AV_BASE, "_未整理")
    out = []
    if not os.path.isdir(root):
        return out
    for dirpath, _dirs, files in os.walk(root):
        for f in files:
            if os.path.splitext(f)[1].lower() not in VIDEO_EXT:
                continue
            fp = os.path.join(dirpath, f)
            try:
                sz = os.path.getsize(fp)
            except OSError:
                sz = 0
            out.append({"code": "", "title": T.clean_name(f), "tags": T.tagify(f),
                        "actors": [], "date": "", "url": "", "magnet": "",
                        "n_magnet": 0, "dir": dirpath, "video": fp, "cover": "",
                        "size": sz, "status": "unsorted", "name": f})
    out.sort(key=lambda x: -x["size"])
    return out


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    av = build_av()
    anime, loose = build_anime()
    bad = build_unsorted()
    ok = [a for a in av if a["status"] == "ok"]

    tag_count = {}
    for a in ok:
        for t in a["tags"]:
            tag_count[t] = tag_count.get(t, 0) + 1
    gcount = {}
    for a in anime:
        for t in a["genres"]:
            gcount[t] = gcount.get(t, 0) + 1

    data = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "av": ok,
        "av_bad": bad,
        "anime": anime,
        "loose": loose,
        "tagCount": dict(sorted(tag_count.items(), key=lambda kv: -kv[1])),
        "genreCount": dict(sorted(gcount.items(), key=lambda kv: -kv[1])),
        "bases": {"av": AV_BASE, "anime": ANIME_BASE},
    }
    js = "window.DATA = " + json.dumps(data, ensure_ascii=False) + ";"
    with open(os.path.join(OUT_DIR, "data.js"), "w", encoding="utf-8") as f:
        f.write(js)
    print(f"AV 成功 {len(ok)} / 未识别 {len(bad)}")
    print(f"番剧 {len(anime)} 部 / 散装 {len(loose)}")
    print("标签数:", len(tag_count), " 番剧主标签:", dict(list(data["genreCount"].items())[:12]))
    print("输出:", os.path.join(OUT_DIR, "data.js"),
          round(os.path.getsize(os.path.join(OUT_DIR, "data.js")) / 1024), "KB")


if __name__ == "__main__":
    main()
