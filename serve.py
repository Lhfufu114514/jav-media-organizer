#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地媒体库服务: 静态页面 + 封面 + 用系统播放器打开文件"""
import hashlib
import http.server
import json
import os
import random
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse

from config import INDEX_DIR as ROOT, AV_BASE as AV_LIB, ANIME_BASE as ANIME_LIB

# 首次运行：建好索引目录，并把仓库自带的 index.html 放进索引目录，做到 clone 完就能跑
HERE = os.path.dirname(os.path.abspath(__file__))
try:
    os.makedirs(ROOT, exist_ok=True)
    _p = os.path.join(ROOT, "index.html")
    if not os.path.exists(_p):
        shutil.copyfile(os.path.join(HERE, "index.html"), _p)
except Exception:
    pass

PORT = int(os.environ.get("PORT", "8777"))
HOST = os.environ.get("HOST", "127.0.0.1")
LAN = HOST not in ("127.0.0.1", "localhost")
LOG = os.path.join(ROOT, "serve_log.txt")
HIST = os.path.join(ROOT, "history.json")
TOKEN_FILE = os.path.join(ROOT, "token.txt")
HIST_MAX = 300
ALLOW = [AV_LIB, ANIME_LIB, ROOT]
AUTHED = set()


def load_token():
    tok = os.environ.get("MEDIA_TOKEN", "").strip()
    if tok:
        return tok
    try:
        if os.path.exists(TOKEN_FILE):
            t = open(TOKEN_FILE, encoding="utf-8").read().strip()
            if t:
                return t
    except Exception:
        pass
    tok = "".join(random.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(10))
    try:
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(tok)
    except Exception:
        pass
    return tok


TOKEN = load_token() if LAN else ""
# 公网暴露时建议再套一层 HTTP Basic 认证: set MEDIA_USER=xx MEDIA_PASS=yy
BASIC_USER = os.environ.get("MEDIA_USER", "").strip()
BASIC_PASS = os.environ.get("MEDIA_PASS", "").strip()
# 也可以写在 auth.txt 里(一行: 用户名:密码)
AUTH_FILE = os.path.join(ROOT, "auth.txt")
if not BASIC_USER and os.path.exists(AUTH_FILE):
    try:
        line = open(AUTH_FILE, encoding="utf-8").read().strip()
        if ":" in line:
            BASIC_USER, BASIC_PASS = line.split(":", 1)
            BASIC_USER, BASIC_PASS = BASIC_USER.strip(), BASIC_PASS.strip()
    except Exception:
        pass

# ---------- 实时转码 (HLS), 给手机用 ----------
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
HLS_DIR = os.path.join(ROOT, ".hls")
HLS_SESSIONS = {}
HLS_LOCK = threading.Lock()
ENC_CHOICE = [None]


def pick_encoder():
    if ENC_CHOICE[0]:
        return ENC_CHOICE[0]
    for name in ("h264_amf", "h264_qsv", "h264_nvenc"):
        try:
            r = subprocess.run(
                [FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                 "-i", "testsrc=d=1:s=320x240", "-c:v", name, "-f", "null", "-"],
                capture_output=True, timeout=25)
            if r.returncode == 0:
                ENC_CHOICE[0] = name
                log("硬件编码器: " + name)
                return name
        except Exception:
            pass
    ENC_CHOICE[0] = "libx264"
    log("没有可用硬编，用 libx264 软编")
    return "libx264"


def bitrate_for(q):
    """按分辨率给码率(kbps)"""
    try:
        q = int(q)
    except Exception:
        q = 720
    if q <= 480:
        return 1200
    if q <= 540:
        return 1700
    if q <= 720:
        return 2600
    return 5000


def enc_args(enc, q):
    br = bitrate_for(q)
    if enc == "h264_amf":
        return ["-c:v", "h264_amf", "-quality", "speed", "-rc", "cbr",
                "-b:v", "%dk" % br, "-maxrate", "%dk" % int(br * 1.25)]
    if enc == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", "fast", "-b:v", "%dk" % br]
    if enc == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-b:v", "%dk" % br]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-maxrate", "%dk" % br, "-bufsize", "%dk" % (br * 2)]


def hls_start(path, ss, q):
    key = hashlib.md5(("%s|%s|%s" % (path, ss, q)).encode("utf-8")).hexdigest()[:12]
    with HLS_LOCK:
        s = HLS_SESSIONS.get(key)
        if s and s["proc"].poll() is None:
            s["last"] = time.time()
            return key
        os.makedirs(HLS_DIR, exist_ok=True)
        d = os.path.join(HLS_DIR, key)
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
        os.makedirs(d, exist_ok=True)
        enc = pick_encoder()

        def spawn(encoder):
            cmd = [FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin"]
            if ss and float(ss) > 0:
                cmd += ["-ss", str(ss)]
            cmd += ["-i", path, "-map", "0:v:0", "-map", "0:a:0?", "-sn"]
            cmd += enc_args(encoder, q)
            cmd += ["-vf", "scale=-2:min(%d\\,ih),format=yuv420p" % int(q)]
            cmd += ["-c:a", "aac", "-b:a", "128k", "-ac", "2",
                    "-f", "hls", "-hls_time", "4", "-hls_list_size", "0",
                    "-hls_playlist_type", "event", "-hls_flags", "independent_segments",
                    "-hls_segment_filename", os.path.join(d, "seg%05d.ts"),
                    os.path.join(d, "index.m3u8")]
            ef = open(os.path.join(d, "ffmpeg.log"), "ab")
            return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=ef)

        proc = spawn(enc)
        time.sleep(1.5)
        if proc.poll() is not None and enc != "libx264":
            # 硬编失败(常见于 10bit 片源), 退回软编重来
            log("硬编 %s 失败，改 libx264: %s" % (enc, os.path.basename(path)))
            enc = "libx264"
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d, exist_ok=True)
            proc = spawn(enc)
        with open(os.path.join(d, "session.json"), "w", encoding="utf-8") as f:
            json.dump({"path": path, "ss": ss, "q": q, "enc": enc}, f, ensure_ascii=False)
        HLS_SESSIONS[key] = {"dir": d, "proc": proc, "started": time.time(),
                             "last": time.time(), "enc": enc, "path": path}
        log("转码开始 %s  编码器=%s  ss=%s  q=%s" % (key, enc, ss, q))
        return key


def hls_janitor():
    while True:
        time.sleep(300)
        now = time.time()
        with HLS_LOCK:
            for k in list(HLS_SESSIONS.keys()):
                s = HLS_SESSIONS[k]
                if now - s["last"] > 1800:
                    try:
                        s["proc"].kill()
                    except Exception:
                        pass
                    shutil.rmtree(s["dir"], ignore_errors=True)
                    del HLS_SESSIONS[k]


# ---------- 并发控制: 按 CPU 余量决定档位, 放不下就排队 ----------
MAX_VIEWERS = int(os.environ.get("MAX_VIEWERS", "4"))     # 最多几台设备同时连
VIEW_WINDOW = 45
VIEWERS = {}          # cid -> {"ts": 时间, "q": 当前档位}
VIEW_LOCK = threading.Lock()

CORES = os.cpu_count() or 8
RESERVE = 2           # 给系统留的核数
COST = {480: 1.0, 540: 1.6, 720: 3.0, 1080: 6.5}   # 每路的核数开销(实测)


def qcost(q):
    try:
        return COST[int(q)]
    except Exception:
        return 3.0


def planner(want, used):
    """在剩余算力里挑能给的最高档; 放不下返回 None"""
    want = int(want) if str(want).isdigit() else 720
    for q in [x for x in (1080, 720, 540, 480) if x <= want]:
        if used + qcost(q) <= CORES - RESERVE:
            return q
    return None


def peer_id(handler):
    """隧道来的请求用 CF-Connecting-IP 区分设备, 局域网用对端 IP"""
    for h in ("CF-Connecting-IP", "X-Forwarded-For", "X-Real-IP"):
        v = handler.headers.get(h)
        if v:
            return v.split(",")[0].strip()
    return handler.client_address[0]


def view_prune():
    now = time.time()
    with VIEW_LOCK:
        for k in [k for k, v in VIEWERS.items() if now - v["ts"] > VIEW_WINDOW]:
            VIEWERS.pop(k, None)
        return {k: dict(v) for k, v in VIEWERS.items()}


def view_touch(me, q=None):
    with VIEW_LOCK:
        cur = VIEWERS.get(me)
        VIEWERS[me] = {"ts": time.time(), "q": (q if q is not None else (cur or {}).get("q", 720))}


def others_count(me, snapshot):
    return len([k for k in snapshot if k != me])


def used_cores(me, snapshot):
    return sum(qcost(v.get("q", 720)) for k, v in snapshot.items() if k != me)


QUEUE_PAGE = """<!doctype html><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<title>排队中</title>
<style>
 body{margin:0;height:100vh;background:#0e1014;color:#e6e9ef;font:15px/1.8 "Microsoft YaHei",sans-serif;
      display:flex;align-items:center;justify-content:center;text-align:center}
 .box{padding:28px 30px;max-width:420px}
 h2{margin:0 0 10px;font-size:19px;color:#ff5c5c}
 p{margin:6px 0;color:#9aa3b2;font-size:14px}
 b{color:#e6e9ef}
 button{margin-top:18px;padding:10px 22px;border-radius:10px;border:0;background:#ff5c5c;color:#fff;
        font-size:15px;font-weight:600;cursor:pointer}
 .dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#59a7ff;margin-right:6px;
      animation:blink 1.2s infinite}
 @keyframes blink{50%{opacity:.25}}
</style>
<div class=box>
  <h2>现在人满了</h2>
  <p>这台机器最多同时给 <b>__MAX__</b> 台设备转码。</p>
  <p>当前已经有 <b>__NOW__</b> 台在看，你可能要等一会儿。</p>
  <p style="margin-top:16px"><span class=dot></span>页面会自动重试，不用一直点</p>
  <button onclick="location.reload()">马上重试</button>
</div>
<script>
setTimeout(()=>location.reload(), 10000);
</script>
"""

WATCH_PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1,user-scalable=no">
<title>播放</title>
<style>
 html,body{margin:0;height:100%;background:#000;color:#ddd;font:14px/1.6 "Microsoft YaHei",sans-serif;
      overflow:hidden;display:flex;flex-direction:column}
 #v{flex:1 1 auto;min-height:0;width:100%;background:#000;display:block}
 #bar{flex:0 0 auto;padding:8px 10px calc(8px + env(safe-area-inset-bottom));
      background:#141414;border-top:1px solid #222;display:flex;gap:6px;align-items:center;
      flex-wrap:wrap;font-size:13px}
 #bar button,#bar input,#bar select{padding:5px 9px;border-radius:7px;border:1px solid #333;
      background:#1b1b1b;color:#ddd;font-size:13px;line-height:1.2}
 #bar input{width:58px;text-align:center}
 #bar select{padding-right:4px}
 #bar span{color:#8a8a8a;font-size:12px}
 @media (max-width:620px){#info{display:none}}
 #msg{position:fixed;left:0;right:0;top:42%;text-align:center;color:#888;font-size:14px}
</style>
<video id=v controls playsinline webkit-playsinline autoplay></video>
<div id=msg>正在转码，稍等…</div>
<div id=bar>
  <button id=back>«10m</button>
  <button id=fwd>10m»</button>
  <input id=min type=number min=0 step=1 placeholder="分">
  <button id=jump>跳</button>
  <select id=qsel>
    <option value=480>480p</option>
    <option value=540>540p</option>
    <option value=720>720p</option>
    <option value=1080>1080p</option>
  </select>
  <span id=info></span>
</div>
<script src="/hls.min.js"></script>
<script>
const qs = new URLSearchParams(location.search);
const P = qs.get('p') || '', T = qs.get('t') || '';
let Q = '__Q__' || qs.get('q') || '720';
let ss = parseInt(qs.get('ss') || '0', 10) || 0;
const v = document.getElementById('v'), msg = document.getElementById('msg'), info = document.getElementById('info');
const qsel = document.getElementById('qsel');
qsel.value = Q;
info.textContent = '起点 ' + Math.floor(ss/60) + ' 分';

function srcFor(sec){
  return '/hls.m3u8?p=' + encodeURIComponent(P) + '&ss=' + sec + '&q=' + Q + (T ? '&t=' + encodeURIComponent(T) : '');
}
let hls = null;
function load(sec){
  ss = Math.max(0, sec|0);
  const url = srcFor(ss);
  msg.style.display = 'block';
  if (window.Hls && Hls.isSupported()){
    if (hls) hls.destroy();
    hls = new Hls({maxBufferLength: 30});
    hls.loadSource(url); hls.attachMedia(v);
    hls.on(Hls.Events.MANIFEST_PARSED, ()=>{ msg.style.display='none'; v.play().catch(()=>{}); });
    hls.on(Hls.Events.ERROR, (e,d)=>{ if(d && d.fatal){ info.textContent = '播放出错: ' + (d.details||''); } });
  } else {
    v.src = url; v.play().catch(()=>{}); msg.style.display='none';
  }
}
v.addEventListener('playing', ()=>{ msg.style.display='none'; });
document.getElementById('back').onclick = ()=> load(ss + Math.max(0, v.currentTime) - 600);
document.getElementById('fwd').onclick  = ()=> load(ss + Math.max(0, v.currentTime) + 600);
document.getElementById('jump').onclick = ()=>{ const m = parseInt(document.getElementById('min').value||'0',10); if(!isNaN(m)) load(m*60); };
qsel.onchange = ()=>{ Q = qsel.value; info.textContent = '切到 ' + Q + 'p'; load(ss + Math.max(0, Math.floor(v.currentTime || 0))); };
// 心跳: 暂停/挂起时也占着名额, 避免回来被挤掉
setInterval(()=>{ try{ fetch('/slots' + (T ? '?t=' + encodeURIComponent(T) : '')); }catch(e){} }, 20000);
load(ss);
</script>
"""

# 系统默认关联可能是坏的(指向已不存在的播放器), 按顺序兜底
PLAYERS = [
    r"C:\Program Files\DAUM\PotPlayer\PotPlayerMini64.exe",
    r"C:\Program Files (x86)\DAUM\PotPlayer\PotPlayerMini.exe",
    r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
    r"C:\Program Files\mpv\mpv.exe",
    r"C:\Program Files (x86)\Windows Media Player\wmplayer.exe",
    r"C:\Program Files\Windows Media Player\wmplayer.exe",
]


def play_file(path):
    """先试系统默认, 失败就按 PLAYERS 顺序兜底; 返回 (ok, 说明)"""
    try:
        os.startfile(path)
        log("play(系统默认): " + path)
        return True, "系统默认播放器"
    except Exception as e:
        log("play 系统默认失败: %s (%s)" % (path, e))
    for exe in PLAYERS:
        if os.path.exists(exe):
            try:
                subprocess.Popen([exe, path])
                log("play(%s): %s" % (os.path.basename(exe), path))
                return True, os.path.basename(exe)
            except Exception as e:
                log("play %s 失败: %s" % (exe, e))
    return False, "系统默认播放器不可用，也没找到 PotPlayer/VLC/MPV"

MIME = {".html": "text/html; charset=utf-8", ".js": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif",
        ".json": "application/json; charset=utf-8"}


def log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + str(msg) + "\n")
    except Exception:
        pass


def allowed(p):
    rp = os.path.abspath(p)
    return any(os.path.normcase(rp).startswith(os.path.normcase(os.path.abspath(a)))
               for a in ALLOW)


# ---------- 观看记录 ----------
_hist_lock = threading.Lock()


def hist_load():
    try:
        with open(HIST, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, list) else []
    except Exception:
        return []


def hist_save(items):
    tmp = HIST + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items[:HIST_MAX], f, ensure_ascii=False, indent=1)
    os.replace(tmp, HIST)


def hist_record(path, meta):
    """meta: 客户端传的 {k,t,s,c,ep,n,f}"""
    meta = meta if isinstance(meta, dict) else {}
    with _hist_lock:
        items = hist_load()
        key = os.path.normcase(path)
        old = None
        rest = []
        for it in items:
            if os.path.normcase(it.get("key", "")) == key:
                old = it
            else:
                rest.append(it)
        entry = {
            "key": path,
            "k": meta.get("k", ""),
            "t": meta.get("t", ""),
            "s": meta.get("s", ""),
            "c": meta.get("c", ""),
            "f": meta.get("f", ""),
            "ep": meta.get("ep", 0),
            "n": meta.get("n", 1),
            "ts": int(time.time()),
            "plays": (int(old.get("plays", 0)) + 1) if old else 1,
        }
        items = [entry] + rest
        hist_save(items)
        return entry


def hist_remove(key):
    with _hist_lock:
        items = hist_load()
        nk = os.path.normcase(key)
        items = [i for i in items if os.path.normcase(i.get("key", "")) != nk]
        hist_save(items)


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def log_message(self, fmt, *args):
        pass

    def end_headers(self):
        # 页面不许缓存，避免手机端拿着旧界面
        pth = self.path.split("?")[0]
        if pth in ("/", "/index.html", "") or pth.endswith(".html"):
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        super().end_headers()

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")   # 允许 file:// 页面调用
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _deny(self):
        page = ("<!doctype html><meta charset='utf-8'>"
                "<body style='background:#0e1014;color:#e6e9ef;font:15px/1.7 \"Microsoft YaHei\";padding:60px'>"
                "<h2 style='color:#ff5c5c'>需要访问令牌</h2>"
                "<p>这个地址打开了局域网访问，必须带令牌才能进。</p>"
                "<p>在电脑上打开 <b>E:\\媒体库索引\\token.txt</b>，把里面的字符串拼到地址后面：</p>"
                "<p style='font-family:Consolas;color:#59a7ff'>http://&lt;本机IP&gt;:8777/?t=&lt;令牌&gt;</p>"
                "</body>")
        b = page.encode("utf-8")
        self.send_response(403)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        p = (qs.get("p") or [""])[0]

        # 可选: HTTP Basic 认证(公网暴露时用)
        if BASIC_USER:
            import base64
            auth = self.headers.get("Authorization", "")
            ok = False
            if auth.startswith("Basic "):
                try:
                    bu, _, bpw = base64.b64decode(auth[6:]).decode("utf-8", "replace").partition(":")
                    ok = (bu == BASIC_USER and bpw == BASIC_PASS)
                except Exception:
                    ok = False
            if not ok:
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="media"')
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

        # 局域网模式: 一次令牌校验通过后, 该 IP 后续请求放行(含 data.js/封面)
        if TOKEN:
            ip = self.client_address[0]
            if ip not in AUTHED:
                if (qs.get("t") or [""])[0] != TOKEN:
                    self._deny()
                    return
                AUTHED.add(ip)
                log("授权访问: " + ip)

        if u.path == "/history":
            self._json({"items": hist_load()})
            return

        if u.path == "/history/remove":
            if p:
                hist_remove(p)
            self._json({"ok": True, "items": hist_load()})
            return

        if u.path == "/history/clear":
            with _hist_lock:
                hist_save([])
            self._json({"ok": True, "items": []})
            return

        if u.path == "/slots":
            snap = view_prune()
            me = peer_id(self)
            if me in snap:
                view_touch(me)
            self._json({"active": len(snap), "max": MAX_VIEWERS,
                        "others": others_count(me, snap),
                        "cores": CORES, "used": round(used_cores(me, snap), 1),
                        "allowed": (me in snap) or (len(snap) < MAX_VIEWERS)})
            return

        if u.path == "/watch":
            me = peer_id(self)
            snap = view_prune()
            want = (qs.get("q") or ["720"])[0]
            if me not in snap and len(snap) >= MAX_VIEWERS:
                body = (QUEUE_PAGE.replace("__MAX__", str(MAX_VIEWERS))
                        .replace("__NOW__", str(len(snap)))).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            qv = planner(want, used_cores(me, snap))
            if qv is None:
                body = (QUEUE_PAGE.replace("__MAX__", str(MAX_VIEWERS))
                        .replace("__NOW__", str(len(snap)))).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            view_touch(me, qv)
            body = WATCH_PAGE.replace("__Q__", str(qv)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if u.path == "/hls.m3u8":
            ss = (qs.get("ss") or ["0"])[0]
            qv = (qs.get("q") or ["720"])[0]
            me = peer_id(self)
            snap = view_prune()
            if me not in snap and len(snap) >= MAX_VIEWERS:
                self._json({"ok": False, "err": "busy", "queue": True}, 429)
                return
            planned = planner(qv, used_cores(me, snap))
            if planned is None:
                self._json({"ok": False, "err": "busy", "queue": True}, 429)
                return
            qv = str(planned)
            view_touch(me, qv)
            if not p or not os.path.isfile(p) or not allowed(p):
                self._json({"ok": False, "err": "bad path"})
                return
            key = hls_start(p, ss, qv)
            loc = "/hls/%s/index.m3u8" % key
            if TOKEN:
                loc += "?t=" + urllib.parse.quote(TOKEN)
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if u.path.startswith("/hls/"):
            parts = [x for x in u.path.split("/") if x]
            if len(parts) != 3:
                self.send_error(404)
                return
            key, fname = parts[1], parts[2]
            if "/" in fname or ".." in fname or key not in HLS_SESSIONS:
                self.send_error(404)
                return
            sess = HLS_SESSIONS[key]
            view_touch(peer_id(self))
            fp = os.path.join(sess["dir"], fname)
            deadline = time.time() + 45
            while not os.path.exists(fp) and time.time() < deadline:
                if sess["proc"].poll() is not None and not os.path.exists(fp):
                    break
                time.sleep(0.25)
            if not os.path.exists(fp):
                self.send_error(404)
                return
            sess["last"] = time.time()
            ctype = ("application/vnd.apple.mpegurl" if fname.endswith(".m3u8")
                     else "video/mp2t")
            with open(fp, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(data)
            return

        if u.path == "/img":
            if not p or not os.path.isfile(p) or not allowed(p):
                self.send_error(404)
                return
            ext = os.path.splitext(p)[1].lower()
            try:
                with open(p, "rb") as f:
                    data = f.read()
            except OSError:
                self.send_error(500)
                return
            self.send_response(200)
            self.send_header("Content-Type", MIME.get(ext, "application/octet-stream"))
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return

        if u.path in ("/open", "/play"):
            if not p or not allowed(p):
                self._json({"ok": False, "err": "path not allowed"})
                return
            target = p
            if u.path == "/open" and os.path.isfile(p):
                target = os.path.dirname(p)
            if not os.path.exists(target):
                self._json({"ok": False, "err": "not found"})
                return
            try:
                if u.path == "/play":
                    ok, note = play_file(p)
                    if not ok:
                        self._json({"ok": False, "err": note})
                        return
                    raw = (qs.get("m") or ["{}"])[0]
                    try:
                        meta = json.loads(raw)
                    except Exception:
                        meta = {}
                    entry = hist_record(p, meta)
                    self._json({"ok": True, "note": note, "item": entry})
                else:
                    subprocess.Popen(["explorer", "/select,", os.path.normpath(p)]
                                     if os.path.isfile(p) else ["explorer", os.path.normpath(target)])
                    log("open: " + target)
                    self._json({"ok": True, "path": target})
            except Exception as e:
                log("open/play 失败: %s %s" % (target, e))
                self._json({"ok": False, "err": str(e)})
            return

        return super().do_GET()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class Server6(Server):
    """双栈: 同时收 IPv4 和 IPv6"""
    import socket as _socket
    address_family = _socket.AF_INET6

    def server_bind(self):
        import socket as _s
        try:
            self.socket.setsockopt(_s.IPPROTO_IPV6, _s.IPV6_V6ONLY, 0)
        except Exception:
            pass
        super().server_bind()


def lan_ips():
    """找出可给局域网用的 IPv4, 排除回环/TUN/虚拟网卡"""
    import socket
    cand = []
    try:
        import re as _re
        out = subprocess.run(["ipconfig"], capture_output=True, timeout=15).stdout
        text = ""
        for enc in ("gbk", "utf-8", "mbcs", "latin-1"):
            try:
                text = out.decode(enc)
                break
            except Exception:
                continue
        for m in _re.finditer(r"IPv4[^\d]{0,40}(\d+\.\d+\.\d+\.\d+)", text):
            if m.group(1) not in cand:
                cand.append(m.group(1))
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in cand:
                cand.append(ip)
    except Exception:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
        if ip not in cand:
            cand.append(ip)
        s.close()
    except Exception:
        pass

    def score(ip):
        parts = ip.split(".")
        if len(parts) != 4:
            return -1
        if ip.startswith(("127.", "169.254.", "198.18.", "198.19.", "0.")):
            return -1
        a, b = int(parts[0]), int(parts[1])
        if a == 192 and b == 168:
            return 3
        if a == 10:
            return 2
        if a == 172 and 16 <= b <= 31:
            return 1
        return 0

    cand = [i for i in cand if score(i) >= 0]
    cand.sort(key=score, reverse=True)
    return cand


def lan_ipv6():
    """拿可用的全局 IPv6(优先非临时地址)"""
    import re as _re
    out = []
    try:
        txt = subprocess.run(["ipconfig"], capture_output=True, timeout=15).stdout
        dec = ""
        for enc in ("gbk", "utf-8", "mbcs", "latin-1"):
            try:
                dec = txt.decode(enc)
                break
            except Exception:
                continue
        for m in _re.finditer(r"(?:IPv6[^\d]{0,40})(2[0-9a-fA-F]{3}:[0-9a-fA-F:]+)", dec):
            ip = m.group(1).strip()
            if ip not in out:
                out.append(ip)
    except Exception:
        pass
    return out


def main():
    os.chdir(ROOT)
    if LAN:
        ips = lan_ips()[:1]
        lines = ["本机： http://127.0.0.1:%d/?t=%s" % (PORT, TOKEN)]
        for ip in ips:
            lines.append("其他设备： http://%s:%d/?t=%s" % (ip, PORT, TOKEN))
        lines.append("")
        lines.append("同一 WiFi/局域网内用上面的地址打开；换设备要带 ?t= 令牌。")
        lines.append("别人不知道令牌就进不来。")
        v6 = lan_ipv6()
        if v6:
            lines.append("")
            lines.append("== 公网 IPv6 (在外面/4G 下用) ==")
            for ip in v6[:3]:
                lines.append("  http://[%s]:%d/?t=%s" % (ip, PORT, TOKEN))
            lines.append("  SMB:  \\\\[%s]\\Study   (手机: smb://[%s]/Study)" % (v6[0], v6[0]))
        try:
            with open(os.path.join(ROOT, "访问地址.txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except Exception:
            pass
        log("启动服务(局域网) http://%s:%d/  token=%s" % (HOST, PORT, TOKEN))
        print("\n".join(lines))
    else:
        log("启动服务 http://127.0.0.1:%d/" % PORT)
        print("本机访问: http://127.0.0.1:%d/" % PORT)
    # 局域网模式下尽量双栈(IPv4+IPv6), 失败再退回纯 IPv4
    if LAN:
        try:
            with Server6(("::", PORT), H) as httpd:
                log("监听: 双栈 [::]:%d" % PORT)
                print("监听: 双栈 (IPv4 + IPv6)  端口 %d" % PORT)
                httpd.serve_forever()
            return
        except OSError as e:
            log("IPv6 绑定失败(%s)，退回 IPv4" % e)
            print("IPv6 绑定失败，退回纯 IPv4:", e)
    with Server((HOST, PORT), H) as httpd:
        httpd.serve_forever()

if __name__ == "__main__":
    try:
        threading.Thread(target=hls_janitor, daemon=True).start()
        main()
    except Exception:
        log("崩溃:\n" + traceback.format_exc())
        raise
