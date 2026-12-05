# -*- coding: utf-8 -*-
"""集中配置：所有路径都可以用环境变量覆盖，不改代码也能换目录。

    MEDIA_AV_LIB     视频库根目录（番号文件夹所在）   默认 E:\\学习资料
    MEDIA_ANIME_LIB  番剧库根目录                       默认 E:\\新建文件夹 (3)
    MEDIA_INDEX_DIR  索引/封面/服务文件目录            默认 E:\\媒体库索引

Windows 临时设置（当前 PowerShell 窗口有效）：
    $env:MEDIA_AV_LIB = "F:\\AV"
    python build_index.py

永久设置：
    setx MEDIA_AV_LIB "F:\\AV"
"""
import os

AV_BASE = os.environ.get("MEDIA_AV_LIB") or r"E:\学习资料"
ANIME_BASE = os.environ.get("MEDIA_ANIME_LIB") or r"E:\新建文件夹 (3)"
INDEX_DIR = os.environ.get("MEDIA_INDEX_DIR") or r"E:\媒体库索引"

# 抓取站点用的 HTTP 代理，留空 = 直连。国内访问 javbus/javdb 一般需要
PROXY = os.environ.get("MEDIA_PROXY") or ""

# 未整理 / 重复 的固定子目录名
UNSORTED_DIR = "_未整理"
DUP_DIR = "_重复"


def ensure_dirs():
    """建好索引目录，缺目录时给出可读的报错"""
    for d in (INDEX_DIR, os.path.join(INDEX_DIR, "covers")):
        os.makedirs(d, exist_ok=True)
    return INDEX_DIR
