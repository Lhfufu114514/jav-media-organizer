# 本地媒体库整理器（JAV / 番剧）

把一个塞满乱七八糟文件名的本地视频库，整理成 **「一部一个番号文件夹 + 封面 + 磁力」** 的结构，
再生成一个**流媒体风格的本地网页索引**：按标签筛选、按演员搜索、点开就能播，手机也能看。

> 只处理**你自己硬盘上已有的文件**。项目不含、也不提供任何影片资源，抓取端只查询公开的元数据与磁力链接。
> 请在你所在地区法律允许的范围内自用。

---

## 它解决什么问题

| 你原来的样子 | 整理之后 |
|---|---|
| `hhd800.com@MIAA-662-C_X1080X.mp4` 躺在 `新建文件夹` 里 | `E:\学习资料\MIAA-662\MIAA-662.mp4` |
| 想知道某部叫什么、谁演的，得手动搜 | 同目录下有 `cover.jpg` / `movie.nfo` / `磁力.txt` |
| 找片靠翻目录 | 网页里点标签「巨乳」「中文字幕」就筛出来了 |
| 手机上没法看 | 同一局域网/外网穿透打开网页，或直接用「手机播放」转码 |

## 主要能力

- **番号识别**：从目录名/文件名里提取番号，兼容 `ABC-123`、`abc123`、`FC2-PPV-1234567` 等写法，并过滤掉站点水印与分辨率造成的误判（`4K`、`1080P`、`hhd800`、`2048社区` …）。
- **元数据抓取**：javbus 抓封面/标题/标签/演员/磁力；javdb 作为第二数据源（支持 FC2），带 18+ 门禁自动通过。
- **目录规范化**：一部一个文件夹，视频 + `cover.jpg` + `磁力.txt` + `movie.nfo` + `poster.jpg`/`folder.jpg`（硬链接，不占额外空间，给 Jellyfin/Emby 用）。
- **未识别兜底**：识别不出的统一进 `_未整理`，并按标题关键词打标签，仍可在网页里浏览/播放。
- **找重复**：先按体积分组，再算「首尾 4MB + 体积」快速哈希、必要时全量 MD5；同番号多版本则用 ffprobe 比较分辨率/码率/位深/字幕，保留最好的那份。
- **本地服务**：静态页面 + 播放/打开文件夹 + 观看记录 + HLS 实时转码（4K HEVC → 720p H.264，用的是 AMD/Intel 硬编）。支持局域网、Basic 认证、令牌、多路观看排队。

## 环境要求

| 依赖 | 说明 |
|---|---|
| Windows 10/11 | 脚本里用了 `startfile`、硬链接、`ipconfig` 等 Windows 特性 |
| Python 3.10+ | 无第三方依赖，全用标准库 |
| ffmpeg / ffprobe | 转码与画质比较需要，把它们放进 PATH 即可 |
| 播放器（可选） | PotPlayer / VLC / mpv 任一；没有就交给系统默认关联 |
| 代理（国内必需） | 访问 javbus / javdb 需要，设置 `MEDIA_PROXY` |

## 快速开始

```powershell
# 0. 装依赖（可选，用于转码和画质比较）
winget install Gyan.FFmpeg

# 1. 拿到代码
git clone https://github.com/<你的用户名>/jav-media-organizer.git
cd jav-media-organizer

# 2. 告诉它你的库在哪（也可以改 config.py 里的默认值）
$env:MEDIA_AV_LIB    = "E:\学习资料"
$env:MEDIA_ANIME_LIB = "E:\新建文件夹 (3)"
$env:MEDIA_INDEX_DIR = "E:\媒体库索引"
$env:MEDIA_PROXY     = "http://127.0.0.1:7897"   # 你的梯子，没有就留空

# 3. 先小范围试跑，确认能抓到
python av_scrape.py --limit 10 --dry-run

# 4. 正式整理（断点续跑，中断了重跑就行）
python av_scrape.py

# 5. 生成网页索引
python build_index.py

# 6. 启动（或双击 启动.bat）
python serve.py
#  打开 http://127.0.0.1:8777/
```

## 脚本一览

| 脚本 | 作用 | 常用参数 |
|---|---|---|
| `av_scrape.py` | 主整理器：番号 → javbus 抓元数据 → 建目录 → 下封面 → 写磁力 | `--limit N` `--dry-run` `--random` |
| `av_files.py` | 按**单个视频文件**整理（适合一个目录里塞了几百个文件） | 同上 |
| `rescue_javdb.py` | 用 javdb 捞 javbus 没有的番号（含 FC2） | `--limit` `--dry-run` `--sleep` |
| `verify.py` | 用视频文件名里的番号纠正目录名错配 | — |
| `av_meta.py` | 给已有目录补 `movie.nfo` / `poster.jpg` / `folder.jpg` | `--dry-run` `--force` |
| `dedupe.py` | 体积分组 + 哈希查重，重复项移到 `_重复` | `--apply` |
| `quality.py` | 同番号多版本比画质/字幕，保留最好的一份 | `--apply` |
| `build_index.py` | 汇总成 `data.js` 给网页用 | — |
| `serve.py` | 本地服务：页面、播放、记录、转码 | 环境变量 `PORT` `HOST` |
| `bgm_fetch.py` | 抓番剧元数据（Bangumi） | — |
| `get_covers.py` | 批量下载番剧封面 | — |
| `title_tags.py` | 从乱名里抽标签/清洗标题（被 build_index 调用） | — |
| `javdb.py` | javdb 抓取模块（搜索/详情/磁力/演员/标签） | — |

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `MEDIA_AV_LIB` | `E:\学习资料` | 番号文件夹所在的根目录 |
| `MEDIA_ANIME_LIB` | `E:\新建文件夹 (3)` | 番剧根目录 |
| `MEDIA_INDEX_DIR` | `E:\媒体库索引` | 索引、封面、日志、`data.js` 放这里 |
| `MEDIA_PROXY` | 空 | 抓取用 HTTP 代理 |
| `PORT` | `8777` | 服务端口 |
| `HOST` | `127.0.0.1` | 设成 `0.0.0.0` 开启局域网访问 |
| `MEDIA_TOKEN` | 随机生成 | 局域网访问令牌，存 `token.txt` |

## 目录结构

```
<MEDIA_AV_LIB>\
├─ MIAA-662\                  # 番号 = 目录名
│   ├─ MIAA-662.mp4           # 正片
│   ├─ cover.jpg              # 封面（来自 javbus/javdb）
│   ├─ poster.jpg             # 硬链接 → cover.jpg（Jellyfin 认这个）
│   ├─ folder.jpg             # 硬链接 → cover.jpg
│   ├─ movie.nfo              # 标题/演员/标签/番号
│   └─ 磁力.txt                # 前 3 条磁力
├─ _未整理\                    # 识别不出的原样保留
├─ _重复\                      # 判重后多出来的副本（不删，自己确认再清）
└─ ...

<MEDIA_INDEX_DIR>\
├─ index.html   serve.py   data.js   covers\   启动.bat
```

## 常见问题

**Q：抓不到数据 / 一直 403？**
javbus 对详情页限流，跑几百个后会返回 403。脚本会用搜索页的缩略图地址绕过去拿封面；如果整体失败，先确认代理是否生效（`MEDIA_PROXY`），再降低并发（`--sleep`）。

**Q：识别率不高？**
命中率取决于你的命名。能从中提取到番号的基本都能命中；欧美片、国产流出、FC2 中的一部分没有公开条目，会进 `_未整理` —— 那里的文件仍然能在网页里按标签浏览和播放。

**Q：javdb 需要登录？**
浏览器登录 javdb 后，F12 → Network → 任意 `javdb.com` 请求 → Request Headers 里的 `Cookie` 整行复制，存到 `<MEDIA_INDEX_DIR>\javdb_cookie.txt` 一行即可。注意用 Network 面板取，`_jdb_session`、`cf_clearance` 是 HttpOnly，`document.cookie` 取不到。

**Q：手机看不了？**
局域网模式：`$env:HOST="0.0.0.0"; python serve.py`，然后手机访问 `http://<电脑IP>:8777/?t=<token>`，token 在 `token.txt` 里。外网：用 Cloudflare Tunnel 或 Tailscale，别直接把端口暴露到公网。

**Q：转码很慢/占满 CPU？**
`serve.py` 会优先用 `h264_amf`（AMD）或 `h264_nvenc`/`h264_qsv`，失败才退回 `libx264`。核显/独显驱动没装好会掉到软编，速度差 5～10 倍。

## 免责声明

- 本项目仅用于**个人本地文件的归档与检索**，不存储、不分发任何影片内容。
- 抓取到的封面/标题/磁力来自公开站点，版权归原权利人所有。
- 使用本项目产生的一切后果由使用者自行承担，请遵守当地法律法规。

## 许可

MIT License，见 [LICENSE](LICENSE)。
