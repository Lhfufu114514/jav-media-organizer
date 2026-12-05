#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""番剧库 -> Bangumi 标签索引  (E:\\新建文件夹 (3))"""
import json
import os
import re
import time
import urllib.parse
import urllib.request

from config import ANIME_BASE as BASE
HERE = os.path.dirname(os.path.abspath(__file__))
from config import PROXY
UA = "dsh-media-index/1.0 (local)"
OUT_JSON = os.path.join(HERE, "anime_raw.json")


def api(url, body=None, timeout=30):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET")
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def search(kw, limit=8):
    try:
        r = api("https://api.bgm.tv/v0/search/subjects?limit=%d" % limit,
                {"keyword": kw, "filter": {"type": [2, 6]}})
        return r.get("data", []) or []
    except Exception as e:
        print("  search err", kw, e)
        return []


def subject(sid):
    return api(f"https://api.bgm.tv/v0/subjects/{sid}")


SERIES = [
    {"folder": "01 [VCB-S]Bakemonogatari[1080p][化物语]", "queries": ["化物語", "Bakemonogatari"], "ids": [1671]},
    {"folder": "BLACK SUN", "queries": ["仮面ライダーBLACK SUN", "Kamen Rider Black Sun"], "ids": [332583]},
    {"folder": "Cat's Eye_TV+Film+Manga+CD+Other_dub jpn,chn sub chs (2023-11-20)",
     "queries": ["キャッツ・アイ", "猫眼三姐妹", "Cat's Eye 1983"], "ids": [9304]},
    {"folder": "FATE", "queries": ["Fate/stay night Unlimited Blade Works", "Fate/stay night"], "ids": [95225, 109386, 3484]},
    {"folder": "RIDER TIME Decade VS ZI-O", "queries": ["RIDER TIME 仮面ライダーディケイド VS ジオウ", "ディケイド VS ジオウ"], "ids": [323153]},
    {"folder": "[DBD-Raws][咒术回战][01-24TV全集+小剧场][1080P][BDRip][HEVC-10bit][简繁外挂][FLAC][MKV]",
     "queries": ["呪術廻戦", "咒术回战"], "ids": [294993]},
    {"folder": "[DBD-Raws][恶魔高校 第一季][01-14TV全集+SP][1080P][BDRip][HEVC-10bit][简繁外挂][FLAC][MKV]",
     "queries": ["ハイスクールD×D", "恶魔高校D×D"], "ids": [15910]},
    {"folder": "[DBD-Raws][恶魔高校 第二季][01-13TV全集+SP+特典映像][1080P][BDRip][HEVC-10bit][简繁外挂][FLAC][MKV]",
     "queries": ["ハイスクールD×D NEW", "恶魔高校D×D NEW"], "ids": [48700]},
    {"folder": "[DBD-Raws][恶魔高校 第三季][01-13TV全集+SP+特典映像][1080P][BDRip][HEVC-10bit][简繁外挂][FLAC][MKV]",
     "queries": ["ハイスクールD×D BorN", "恶魔高校D×D BorN"], "ids": [106212]},
    {"folder": "[DBD-Raws][恶魔高校 第四季][00-12TV全集][1080P][BDRip][HEVC-10bit][简繁外挂][FLAC][MKV]",
     "queries": ["ハイスクールD×D HERO", "恶魔高校D×D HERO"], "ids": [195845]},
    {"folder": "[DBD-Raws][死神][001-366TV全集][日版&美版][1080P][BDRip][HEVC-10bit][FLAC][MKV]",
     "queries": ["BLEACH", "死神 BLEACH"], "ids": [1600]},
    {"folder": "[KTXP][Rokudenashi_Majutsu_Koushi_to_Akashic_Records][01-12][GB][1080p][BDrip]",
     "queries": ["ロクでなし魔術講師と禁忌教典", "不正经的魔术讲师与禁忌教典"], "ids": [174138]},
    {"folder": "[Sakurato][20210410] 86—Eitishikkusu— [01-23 Fin v3][TVRip][1080p][CHS]",
     "queries": ["86―エイティシックス―", "86-不存在的战区-"], "ids": [302189, 331887]},
    {"folder": "[VCB-Studio] Seikon no Qwaser", "queries": ["聖痕のクェイサー", "圣痕炼金士"], "ids": [3479, 10565]},
    {"folder": "【魔弹战记龙剑道】【上将1440p日语繁中】", "queries": ["魔弾戦記リュウケンドー", "魔弹战记龙剑道"], "ids": [212252]},
    {"folder": "亲爱的妈妈", "queries": ["DEAR GAGA", "仮面ライダーリバイス ディアガガ"], "ids": [372147]},
    {"folder": "未来日记 [1-26+OVA]BDrip&720P[内嵌字幕]", "queries": ["未来日記", "未来日记"], "ids": [16235, 76194, 18299]},
]


def probe():
    for s in SERIES:
        print("\n=== " + s["folder"][:70])
        seen = set()
        for q in s["queries"]:
            for it in search(q):
                if it["id"] in seen:
                    continue
                seen.add(it["id"])
                print("   %-8s %-10s %-42s | %s" % (
                    it["id"], it.get("date", ""), (it.get("name_cn") or it.get("name", ""))[:40],
                    it.get("name", "")[:50]))
            time.sleep(0.8)


def build():
    out = []
    for s in SERIES:
        subs = []
        for sid in s["ids"]:
            try:
                d = subject(sid)
                subs.append({
                    "id": d["id"], "name": d.get("name", ""), "name_cn": d.get("name_cn", ""),
                    "date": d.get("date", ""), "platform": d.get("platform", ""),
                    "summary": (d.get("summary") or "")[:400],
                    "cover": (d.get("images") or {}).get("large", ""),
                    "rating": (d.get("rating") or {}).get("score"),
                    "tags": [t["name"] for t in (d.get("tags") or []) if t.get("count", 0) >= 3][:24],
                    "all_tags": [(t["name"], t.get("count", 0)) for t in (d.get("tags") or [])][:40],
                })
            except Exception as e:
                print("  subject err", sid, e)
            time.sleep(0.5)
        print("%-60s -> %s" % (s["folder"][:58], [x["name_cn"] or x["name"] for x in subs]))
        out.append({"folder": s["folder"], "subjects": subs})
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print("\n写出:", OUT_JSON)


if __name__ == "__main__":
    import sys
    if "--build" in sys.argv:
        build()
    else:
        probe()
