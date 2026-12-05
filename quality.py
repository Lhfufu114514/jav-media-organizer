# -*- coding: utf-8 -*-
"""同番号多版本择优：ffprobe 读分辨率/码率/位深/内嵌字幕，保留最好的一份

用法:
  python quality.py            # 只出报告
  python quality.py --apply    # 把次优的移进 E:\\学习资料\\_重复\\<番号>\\
"""
import os
import re
import sys
import json
import shutil
import subprocess

from config import AV_BASE as BASE
QUAR = os.path.join(BASE, "_重复")
VIDEO = {".mp4", ".mkv", ".avi", ".wmv", ".rmvb", ".mov", ".ts", ".m2ts", ".iso"}
CODE_RE = re.compile(r"^(?:FC2-PPV-\d+|[A-Z0-9]+(?:-[A-Z]+)*-\d+)(?: \(\d+\))?$")
FFPROBE = "ffprobe"


def norm_code(name):
    """从目录名或文件名里抠番号（统一成 PREFIX-1234 形式）"""
    u = name.upper()
    m = re.search(r"FC[-_ ]?2[-_ ]?PPV[-_ ]?(\d{5,8})", u)
    if m:
        return "FC2-PPV-" + m.group(1)
    u = re.sub(r"[\s._]+", "-", u)
    m = re.search(r"(?<![A-Z0-9])([A-Z]{2,6})-(\d{2,5})(?![A-Z0-9])", u)
    if m:
        return "%s-%s" % (m.group(1), m.group(2))
    return ""


def probe(path):
    """返回 {h,w,dur,bitrate,codec,pix,fps,subs:[{lang,title,codec}],audio_n}"""
    cmd = [FFPROBE, "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", path]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=120).stdout
        j = json.loads(out.decode("utf-8", "ignore") or "{}")
    except Exception:
        return None
    if not j.get("streams"):
        return None
    vs = [s for s in j["streams"] if s.get("codec_type") == "video"]
    ss = [s for s in j["streams"] if s.get("codec_type") == "subtitle"]
    au = [s for s in j["streams"] if s.get("codec_type") == "audio"]
    if not vs:
        return None
    v = vs[0]
    fmt = j.get("format", {})
    try:
        dur = float(fmt.get("duration") or v.get("duration") or 0)
    except ValueError:
        dur = 0.0
    try:
        br = int(fmt.get("bit_rate") or 0)
    except ValueError:
        br = 0
    if not br and dur:
        br = int(os.path.getsize(path) * 8 / dur)
    fps = 0.0
    try:
        num, den = (v.get("avg_frame_rate") or "0/1").split("/")
        fps = float(num) / float(den or 1)
    except Exception:
        pass
    return {
        "h": int(v.get("height") or 0), "w": int(v.get("width") or 0),
        "dur": dur, "bitrate": br, "codec": v.get("codec_name") or "",
        "pix": v.get("pix_fmt") or "", "fps": fps,
        "audio_n": len(au),
        "subs": [{"lang": (s.get("tags", {}) or {}).get("language", ""),
                  "title": (s.get("tags", {}) or {}).get("title", ""),
                  "codec": s.get("codec_name", "")} for s in ss],
    }


def has_subs(info, name):
    if info and info["subs"]:
        return True
    return bool(SUB_NAME.search(os.path.basename(name)))


def score(info, name=""):
    """越大越好：内嵌/硬字幕 > 分辨率像素数 > 码率 > 10bit > 高帧率"""
    if not info:
        return (-1,)
    return (1 if has_subs(info, name) else 0, info["h"] * info["w"], info["bitrate"],
            1 if "10" in info["pix"] else 0, int(info["fps"] or 0))

def fmt_size(n):
    return "%.1fG" % (n / 1024 ** 3) if n >= 1024 ** 3 else "%.0fM" % (n / 1024 ** 2)


def desc(info, size):
    if not info:
        return "读取失败"
    sub = ""
    if info["subs"]:
        langs = "/".join(sorted({(s["lang"] or "und") for s in info["subs"]}))
        sub = " 字幕%s(%d)" % (langs, len(info["subs"]))
    return "%dp %s %.1fMbps %s%s" % (info["h"], fmt_size(size),
                                     info["bitrate"] / 1e6, info["pix"], sub)


SUB_NAME = __import__("re").compile(r"字幕|中字|中文字幕|繁体|简体|CHS|CHT|\[C\]|_C_|-C\.", __import__("re").I)


def _dir_code(path):
    """番号只认目录名：向上找第一个像番号的目录（跳过 _未整理 / 新建文件夹 / 盘根）"""
    SKIP = {"_未整理", "新建文件夹", "_重复"}
    p = os.path.dirname(path)
    for _ in range(4):
        b = os.path.basename(p)
        if not b or p == BASE:
            break
        if b in SKIP:
            p = os.path.dirname(p)
            continue
        if CODE_RE.match(b):
            return norm_code(b) if not re.match(r"FC2", b, re.I) else b.upper()
        c = norm_code(b)
        if c and re.match(r"^(?:FC2-PPV-\d+|[A-Z0-9]+-\d+)$", c):
            return c
        p = os.path.dirname(p)
    return ""


CODE_DIR = __import__("re").compile(r"^((?:FC2-PPV-\d+|[A-Z0-9]+(?:-[A-Z]+)*-\d+))(?: \((\d+)\))?$")


def _vid(path):
    return os.path.splitext(path)[1].lower() in VIDEO


def collect():
    """organized: 番号目录(单视频) ; loose: _未整理 里文件名带同一番号的散文件"""
    organized, loose = {}, {}
    uns = os.path.join(BASE, "_未整理")
    for root, sub, files in os.walk(BASE):
        if root.startswith(QUAR):
            sub[:] = []
            continue
        if root == BASE:
            continue
        if root.startswith(uns):
            sub[:] = []
            for r2, _s2, f2 in os.walk(root):
                for f in f2:
                    if not _vid(f):
                        continue
                    c = norm_code(f)
                    if c:
                        fp = os.path.join(r2, f)
                        try:
                            loose.setdefault(c, []).append((fp, os.path.getsize(fp)))
                        except OSError:
                            pass
            continue
        if os.path.dirname(root) != BASE:
            sub[:] = []
            continue
        b = os.path.basename(root)
        m = CODE_DIR.match(b)
        if not m:
            continue
        vids = [os.path.join(root, f) for f in files if _vid(f)]
        if len(vids) != 1:
            continue
        try:
            organized.setdefault(m.group(1), (vids[0], os.path.getsize(vids[0])))
        except OSError:
            pass
    groups = []
    for code, (ov, osz) in organized.items():
        cand = loose.get(code, [])
        if not cand:
            continue
        groups.append({"code": code, "organized": (ov, osz), "loose": cand})
    return groups

def cluster(items, infos):
    """按时长把同番号文件分组，只有时长接近的才算同一部片的不同版本"""
    pairs = [(p, s, i) for (p, s), i in zip(items, infos)]
    out = []
    for p, s, i in pairs:
        if not i:
            continue
        for grp in out:
            d0 = grp[0][2]["dur"]
            if d0 and i["dur"] and abs(d0 - i["dur"]) / max(d0, i["dur"]) <= 0.12:
                grp.append((p, s, i))
                break
        else:
            out.append([(p, s, i)])
    return [g for g in out if len(g) > 1]

def main():
    apply = "--apply" in sys.argv
    groups = collect()
    done = moved = 0
    freed = 0
    detail = []
    for g in groups:
        code, org, cand = g["code"], g["organized"], g["loose"]
        oi = probe(org[0])
        if not oi or oi["dur"] < 300:
            continue
        keep_better = []
        for p, s in cand:
            i = probe(p)
            if not i or i["dur"] < 300:
                continue
            if abs(i["dur"] - oi["dur"]) / max(i["dur"], oi["dur"]) > 0.05:
                continue          # 时长差超 5%，不是同一部
            keep_better.append((p, s, i))
        if not keep_better:
            continue
        allv = [(org[0], org[1], oi)] + keep_better
        allv.sort(key=lambda x: score(x[2], x[0]), reverse=True)
        best = allv[0]
        if score(allv[1][2], allv[1][0]) == score(best[2], best[0]) and allv[1][1] > best[1]:
            best, others = allv[1], [allv[0]] + allv[2:]
        else:
            others = allv[1:]
        done += 1
        detail.append({"code": code, "keep": {"p": best[0], "s": best[1], "d": desc(best[2], best[1])},
                       "drop": [{"p": p, "s": s, "d": desc(i, s)} for p, s, i in others]})
        print("\n%s  保留: %s" % (code, os.path.basename(best[0])))
        print("        %s" % desc(best[2], best[1]))
        for p, s, i in others:
            print("   丢弃: %s" % os.path.basename(p))
            print("         %s" % desc(i, s))
        if apply:
            d = os.path.join(QUAR, code)
            os.makedirs(d, exist_ok=True)
            for p, s, i in others:
                if p == org[0]:
                    continue          # 目录里的那份先不动
                dst = os.path.join(d, os.path.basename(p))
                if os.path.exists(dst):
                    dst = os.path.join(d, "loose__" + os.path.basename(p))
                try:
                    shutil.move(p, dst)
                    moved += 1
                    freed += s
                except Exception as e:
                    print("    移动失败:", e)
            if best[0] != org[0]:
                # 散文件更好：把它换进番号目录
                ext = os.path.splitext(best[0])[1]
                newp = os.path.join(os.path.dirname(org[0]), code + ext)
                try:
                    if os.path.exists(newp):
                        newp = os.path.join(os.path.dirname(org[0]), code + "_v2" + ext)
                    shutil.move(org[0], os.path.join(d, os.path.basename(org[0])))
                    shutil.move(best[0], newp)
                    freed += org[1]
                    print("   已用更高画质替换目录内视频 -> %s" % os.path.basename(newp))
                except Exception as e:
                    print("    替换失败:", e)
    print("\n可判定的同番号重复组: %d" % done)
    if apply:
        print("移入 _重复: %d 个, 回收 %s" % (moved, fmt_size(freed)))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "quality_report.json"),
              "w", encoding="utf-8") as f:
        json.dump(detail, f, ensure_ascii=False, indent=1)

if __name__ == "__main__":
    main()
