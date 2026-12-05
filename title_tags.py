# -*- coding: utf-8 -*-
"""从文件名/标题里抽标签，给「未整理」那批没有番号的文件做归类。
思路：先洗掉站点水印和扩展名，再用词典命中；命中不了就归到「其他」。
"""
import os
import re

WATER = re.compile(
    r"(?i)(?:\[[^\]]{0,24}\]|【[^】]{0,24}】|(?:www\.)?[a-z0-9\-]{2,20}\.(?:com|cc|org|net|tv|xyz|top|pro|vip|me|info)"
    r"|hhd\d{3}|thzu|bt-btt|btt|2048|big2048|fun2048|kfa55|nyap2p|vr9080|bo99|9288|489155|4k2|gc2048"
    r"|fengniao\d*|sex8|uuj95|tuu\d+|@)")

# (标签, 正则) —— 顺序无关，命中即加
RULES = [
    # 来源 / 厂牌
    ("国产自拍", r"国产|自拍|网红|探花|大神|91|麻豆|蜜桃|果冻|星空|天美|swag|onlyfans|of私拍|私拍"),
    ("2048流出", r"2048|流出|首发|原档|无水"),
    ("日系", r"(?i)fc2|無修正|无码|有码|無碼|有碼|jav|tokyo|heyzo|carib|1pondo|pacopacomama"),
    ("欧美", r"(?i)goat|bangbros|blacked|brazzers|realitykings|xvideos|pornhub|milf|anal|xxx|nassty|cock|hustler|private\.|dorcel"
             r"|teenfidelity|pornfidelity|passionhd|tushy|vixen|naughtyamerica|digitalplayground|evilangel|julesjordan"
             r"|onlyfans|fit18|blackedraw|deeper|kink\.|brazzersexxtra|sexart|metart|nubile"),
    ("动漫", r"魔人|対魔忍|异世界|異世界|学園|学园|彼女|姉|妹|勇者|同人|漫画|动画|anime|ova"),
    ("字幕", r"字幕|中字|簡体|简体|繁體|繁体|翻訳|汉化|漢化|字幕組|字幕组|夜桜|脸肿|臉腫"),
    # 角色 / 场景
    ("人妻", r"人妻|已婚|主妇|主婦|妻|夫人|太太"),
    ("学生", r"学生|學生|女大|高中生|初中|JK|校服|学妹|學妹|校园|校園"),
    ("教师", r"教师|教師|老师|老師|先生|家教"),
    ("护士", r"护士|護士|ナース|nurse"),
    ("OL白领", r"OL|白领|白領|职场|職場|秘书|秘書|office|丝袜|絲襪|黑丝|黑絲|高跟"),
    ("空姐", r"空姐|flight|CA"),
    ("女仆", r"女仆|女僕|メイド|maid"),
    ("熟女", r"熟女|御姐|阿姨|继母|繼母|义母|義母|母亲|母親"),
    ("萝莉", r"萝莉|蘿莉|loli|少女|清纯|清純"),
    # 身材
    ("巨乳", r"巨乳|大奶|美乳|爆乳|丰满|豐滿|big.?tit|boob"),
    ("美臀", r"美臀|翘臀|翹臀|大屁股|ass"),
    ("白虎", r"白虎|无毛|無毛|shaved"),
    ("长腿", r"长腿|長腿|美腿|legs"),
    # 玩法
    ("中出", r"中出|内射|內射|creampie|注入"),
    ("口交", r"口交|フェラ|blowjob|口活|深喉"),
    ("颜射", r"颜射|顏射|facial|射脸|射臉"),
    ("肛交", r"肛交|anal|后庭|後庭"),
    ("3P群交", r"3P|双飞|雙飛|群交|多人|gangbang|4P|threesome"),
    ("调教", r"调教|調教|捆绑|捆綁|SM|束缚|束縛|调教|奴"),
    ("丝袜", r"丝袜|絲襪|黑丝|黑絲|白丝|白絲|stocking|pantyhose"),
    ("制服", r"制服|护士服|護士服|教师装|教師裝|警服|校服"),
    ("露出", r"露出|野外|户外|戶外|public|车震|車震"),
    ("自慰", r"自慰|自摸|masturbat|dildo|跳蛋"),
    ("女同", r"女同|lesbian|百合"),
    ("足交", r"足交|足コキ|footjob"),
    ("乳交", r"乳交|パイズリ|titjob"),
    ("接吻", r"接吻|kiss|舌吻"),
    # 剧情
    ("出轨", r"出轨|出軌|偷情|不伦|不倫|affair"),
    ("痴汉", r"痴汉|痴漢|电车|電車|groping"),
    ("强奸", r"强奸|強姦|rape|强暴|強暴"),
    ("家庭", r"家庭|同居|家族|继父|繼父|兄妹|父女"),
    # 画质
    ("4K", r"(?i)4k|2160p|uhd"),
    ("1080P", r"(?i)1080p|fhd"),
    ("高清", r"高清|HD|蓝光|藍光|bluray"),
    ("无码", r"(?i)無修正|无码|無碼|uncensored|leak|流出"),
]

COMPILED = [(tag, re.compile(pat)) for tag, pat in RULES]


def clean_name(name):
    """去掉扩展名和水印，返回可读标题"""
    base = os.path.splitext(os.path.basename(name))[0]
    base = WATER.sub(" ", base)
    base = re.sub(r"[_\.]+", " ", base)
    base = re.sub(r"\s{2,}", " ", base).strip(" -_@")
    return base or os.path.basename(name)


def tagify(name):
    """返回该文件名命中的标签列表（最多 6 个，保持词典顺序）"""
    s = clean_name(name) + " " + name
    hits = [tag for tag, rx in COMPILED if rx.search(s)]
    if not hits:
        # 兜底：纯英文名基本是欧美片，其余归「其他」
        hits = ["欧美"] if not re.search(r"[\u4e00-\u9fa5]", name) else ["其他"]
    # 画质标签排在后面
    order = {"4K": 90, "1080P": 91, "高清": 92, "无码": 93}
    hits.sort(key=lambda t: order.get(t, 0))
    return hits[:6]


if __name__ == "__main__":
    import sys
    for f in sys.argv[1:]:
        print(f, "->", tagify(f))
