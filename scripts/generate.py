#!/usr/bin/env python3
"""生成 GitHub 个人主页用到的 SVG，并刷新 README 里的自动区块。

产物（都在 assets/ 下，每个都有 -light / -dark 两套配色）：
  banner-*.svg        页首横幅（像素猫 Bianbit + 打字动画）
  cards/<repo>-*.svg  项目卡片（Star 数、最新版本、语言）
  stats-*.svg         数据卡片（项目数、Star、版本数、语言占比）
README.md 中 <!--RELEASES:START--> 与 <!--RELEASES:END--> 之间的内容会被替换为最近发布列表。

只依赖标准库。环境变量：
  GH_USER       GitHub 用户名，默认 stargif
  GITHUB_TOKEN  可选，用来提高 API 限额
"""

from __future__ import annotations

import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
README = ROOT / "README.md"
USER = os.environ.get("GH_USER", "stargif")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
CST = timezone(timedelta(hours=8))

# ---------------------------------------------------------------------------
# 想改主页内容，主要改这里
# ---------------------------------------------------------------------------

DISPLAY_NAME = "bian_H"

TYPING_LINES = [  # 只用中文和全角标点，打字动画按字宽 1em 计算
    "写一些让电脑更顺手的小工具。",
    "菜单栏常驻，桌面小窗，安静干活。",
    "把大模型接进真实的日常麻烦里。",
    "接下来，想做些更有用的东西。",
]

CHIPS = ["macOS 小工具", "桌面效率", "AI 应用", "跨境电商数据"]

# 联系方式徽章：生成 assets/contact-<kind>-light/dark.svg。X 账号留空则不生成
EMAIL = "3341467671@qq.com"
X_HANDLE = "bianbianscnt"  # 不带 @
CONTACTS = [dict(kind="mail", text=EMAIL)] + ([dict(kind="x", text="@" + X_HANDLE)] if X_HANDLE else [])

FEATURED = [
    dict(repo="rondelle", cn="晃一下找窗口", en="Rondelle", accent="#3b82f6",
         desc="晃一下鼠标，应用围成一圈：停在哪个上，就列出它在所有桌面的窗口，点一下直达",
         tags=["macOS", "窗口切换"]),
    dict(repo="quietcue", cn="隐形悬浮提词器", en="QuietCue", accent="#8b5cf6",
         desc="共享屏幕时对方看不到的置顶窗口：实时转写对话，用 DeepSeek 给出回答建议",
         tags=["macOS", "Windows", "Electron"]),
    dict(repo="wechat-antirecall", cn="微信防撤回", en="wechat-antirecall", accent="#22c55e",
         desc="别人撤回的消息原样留在聊天里，还在提示中告诉你撤回的是什么",
         tags=["macOS", "Windows"]),
    dict(repo="claude-session-monitor", cn="Claude 会话监控", en="session-monitor", accent="#f97316",
         desc="菜单栏 + 桌面小窗，一眼看清哪些 Claude Code 会话在跑、在等你、跑完没看",
         tags=["macOS", "SwiftUI"]),
    dict(repo="StickerMover", cn="表情搬家", en="StickerMover", accent="#ec4899",
         desc="把 QQ、抖音和本地收藏的表情，整理成飞书、QQ、微信能直接导入的格式",
         tags=["macOS", "支持动图"]),
    dict(repo="jijin-yingkui", cn="基金盈亏", en="FundBar", accent="#ef4444",
         desc="菜单栏常驻今日盈亏，点开看每只基金的当日收益、关联板块和本月收益",
         tags=["macOS", "菜单栏"]),
    dict(repo="amazon_reviews_voc_easy", cn="亚马逊评论分析", en="easy-amazon-voc", accent="#f59e0b",
         desc="上传评论 CSV，AI 自动搭建标签体系并逐条打标，挖出用户的痛点和需求",
         tags=["Web", "AI"]),
]

# ---------------------------------------------------------------------------
# 配色与字体
# ---------------------------------------------------------------------------

FONT = ("'PingFang SC','Hiragino Sans GB','Microsoft YaHei','Noto Sans CJK SC',"
        "'Noto Sans SC','Source Han Sans SC',-apple-system,'Segoe UI',sans-serif")
MONO = "'SF Mono','JetBrains Mono',Menlo,Consolas,'Liberation Mono',monospace"

THEMES = {
    "dark": dict(
        card="#151b23", border="#30363d", text="#e6edf3", muted="#9198a1", pill="#21262d",
        teal="#2dd4bf", yellow="#f5b82e", bg1="#0b1220", bg2="#0e2228",
        dots_op=0.10, glow_op=0.30, shadow_op=0.35, track="#21262d",
    ),
    "light": dict(
        card="#f6f8fa", border="#d0d7de", text="#1f2328", muted="#59636e", pill="#eaeef2",
        teal="#0d9488", yellow="#d4900a", bg1="#f5f9fc", bg2="#e3f3f0",
        dots_op=0.14, glow_op=0.22, shadow_op=0.14, track="#eaeef2",
    ),
}

LANG_COLORS = {
    "Swift": "#F05138", "Python": "#3572A5", "JavaScript": "#f1e05a", "TypeScript": "#3178c6",
    "C++": "#f34b7d", "C": "#555555", "Shell": "#89e051", "HTML": "#e34c26", "CSS": "#663399",
    "PowerShell": "#012456", "Batchfile": "#C1F12E", "Go": "#00ADD8", "Rust": "#dea584",
    "Kotlin": "#A97BFF", "Java": "#b07219", "Vue": "#41b883",
}
OTHER_COLOR = "#8b949e"

# 像素猫 Bianbit（据 codex_pet 里的形象重绘）。K 描边 D 身体 L 浅灰 T 眼睛 W 高光 Y 光标
CAT_HEAD = [
    "...KK" + "." * 12 + "KK...",
    "..KDDK" + "." * 10 + "KDDK..",
    ".KDLLDK" + "." * 8 + "KDLLDK.",
    ".KDLLD" + "K" * 10 + "DLLDK.",
    "KDDLL" + "D" * 12 + "LLDDK",
    "K" + "D" * 20 + "K",
    "K" + "D" * 20 + "K",
    "K" + "D" * 20 + "K",
    "KDDD" + "WTT" + "D" * 8 + "WTT" + "DDDK",
    "KDDD" + "TTT" + "D" * 8 + "TTT" + "DDDK",
    "KDDD" + "TTK" + "D" * 8 + "TTK" + "DDDK",
    "K" + "D" * 9 + "KK" + "D" * 9 + "K",
    "K" + "D" * 20 + "K",
    ".K" + "D" * 18 + "K.",
    ".." + "K" * 18 + "..",
]
CAT_BODY = [
    "....K" + "D" * 12 + "K" + "." * 10,
    "...K" + "D" * 14 + "K" + "." * 9,
    "...K" + "DDDD" + "Y" + "D" * 9 + "K" + "...." + "KK" + "...",
    "...K" + "DDDD" + "YY" + "D" * 8 + "K" + "..." + "K" + "DD" + "K" + "..",
    "...K" + "DDDD" + "YYY" + "D" * 7 + "KKKKK" + "D" + "K" + "...",
    "...K" + "DDDD" + "YYYY" + "D" * 6 + "DDDDD" + "K" + "....",
    "...K" + "DDDD" + "YY" + "D" * 8 + "KKKKK" + ".....",
    "...K" + "DDDDDD" + "Y" + "D" * 7 + "K" + "." * 9,
    "...K" + "D" * 14 + "K" + "." * 9,
    "....K" + "DDD" + "KKKKKK" + "DDD" + "K" + "." * 10,
    "....K" + "LLL" + "K" + "...." + "K" + "LLL" + "K" + "." * 10,
    "....." + "KKK" + "......" + "KKK" + "." * 11,
]
CAT = [row + "." * (28 - len(row)) for row in CAT_HEAD] + CAT_BODY
CAT_PALETTE = {"K": "#14161b", "D": "#3a404c", "L": "#6b7280", "T": "#2dd4bf", "W": "#f0f6fc", "Y": "#f5b82e"}
EYE_ROWS = range(8, 11)
EYE_COLS = list(range(4, 7)) + list(range(15, 18))

# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

CJK_PUNCT = "，。：；！？、「」『』（）《》【】—…·"


def char_w(ch: str, size: float) -> float:
    if ord(ch) >= 0x2E80 or ch in CJK_PUNCT:
        return size
    if ch == " ":
        return size * 0.3
    if ch in "il.,:;'|!()[]":
        return size * 0.32
    if ch in "mwMW":
        return size * 0.86
    if ch.isupper():
        return size * 0.66
    if ch.isdigit():
        return size * 0.58
    return size * 0.54


def text_w(s: str, size: float, mono: bool = False, bold: bool = False) -> float:
    if mono:
        return len(s) * size * 0.61
    w = math.fsum(char_w(c, size) for c in s)  # fsum：各 Python 版本结果一致
    return w * 1.04 if bold else w


def wrap(s: str, size: float, max_w: float, max_lines: int) -> list[str]:
    """按宽度折行：英文单词不拆开，中文标点不放行首；两行时尽量在标点处均衡断开。"""
    tokens = re.findall(r"[A-Za-z0-9_.+\-]+(?: [A-Za-z0-9_.+\-]+)*|\s|.", s)
    if text_w(s, size) <= max_w:
        return [s]
    if max_lines >= 2:
        best = None
        for i in range(1, len(tokens)):
            a, b = "".join(tokens[:i]).rstrip(), "".join(tokens[i:]).lstrip()
            if not a or not b or b[0] in CJK_PUNCT:
                continue
            wa, wb = text_w(a, size), text_w(b, size)
            if wa > max_w or wb > max_w:
                continue
            score = abs(wa - wb) - (size * 14 if a[-1] in "，：；。、" else 0)
            if best is None or score < best[0]:
                best = (score, [a, b])
        if best:
            return best[1]
    lines, cur = [], ""
    for tok in tokens:
        cand = cur + tok
        if text_w(cand, size) <= max_w or not cur.strip():
            cur = cand
        elif tok in CJK_PUNCT:  # 标点挂在行尾
            cur = cand
        else:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.rstrip())
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and text_w(last + "…", size) > max_w:
            last = last[:-1]
        lines[-1] = last.rstrip("，、 ") + "…"
    return lines


def svg_open(w: int, h: int, label: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
            f'viewBox="0 0 {w} {h}" role="img" aria-label="{escape(label, {chr(34): "&quot;"})}">'
            f'<title>{escape(label)}</title>')


def fmt(n: float) -> str:
    return f"{n:.2f}".rstrip("0").rstrip(".")


def star_path(cx: float, cy: float, r: float) -> str:
    import math
    pts = []
    for i in range(10):
        rad = r if i % 2 == 0 else r * 0.45
        a = -math.pi / 2 + i * math.pi / 5
        pts.append(f"{fmt(cx + rad * math.cos(a))},{fmt(cy + rad * math.sin(a))}")
    return "M" + " L".join(pts) + " Z"


def pixel_rects(rows: list[str], ox: float, oy: float, s: float, palette: dict,
                skip=lambda r, c: False) -> str:
    """把像素网格合并成横向色块，减少 rect 数量。"""
    out = []
    for r, row in enumerate(rows):
        c = 0
        while c < len(row):
            ch = row[c]
            if ch == "." or skip(r, c):
                c += 1
                continue
            start = c
            while c < len(row) and row[c] == ch and not skip(r, c):
                c += 1
            out.append(f'<rect x="{fmt(ox + start * s)}" y="{fmt(oy + r * s)}" '
                       f'width="{fmt((c - start) * s)}" height="{fmt(s)}" fill="{palette[ch]}"/>')
    return "".join(out)


# ---------------------------------------------------------------------------
# GitHub 数据
# ---------------------------------------------------------------------------

def api(path: str, tries: int = 3):
    req = urllib.request.Request(
        "https://api.github.com" + path,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "profile-readme-generator",
                 "X-GitHub-Api-Version": "2022-11-28"},
    )
    if TOKEN:
        req.add_header("Authorization", f"Bearer {TOKEN}")
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == tries - 1:
                raise
        except urllib.error.URLError:
            if attempt == tries - 1:
                raise
        time.sleep(2 ** attempt * 3)


def api_all(path: str, per_page: int = 100) -> list:
    """自动翻页，取完所有结果。"""
    out, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        batch = api(f"{path}{sep}per_page={per_page}&page={page}")
        out.extend(batch)
        if len(batch) < per_page:
            return out
        page += 1


def fetch():
    # 只统计有内容的公开原创仓库；主页仓库本身不算
    # 新仓库的 size 要过一阵才统计出来，先是 0，所以识别出语言的也算有内容
    repos = [r for r in api_all(f"/users/{USER}/repos?type=owner")
             if not r.get("private") and not r.get("fork") and r["name"].lower() != USER.lower()
             and (r.get("size", 0) > 0 or r.get("language"))]
    by_name = {r["name"]: r for r in repos}
    langs: dict[str, int] = {}
    releases = []
    for r in repos:
        for lang, n in api(f"/repos/{USER}/{r['name']}/languages").items():
            langs[lang] = langs.get(lang, 0) + n
        for rel in api_all(f"/repos/{USER}/{r['name']}/releases"):
            if rel.get("draft") or not rel.get("published_at"):
                continue
            releases.append(dict(repo=r["name"], tag=rel["tag_name"], url=rel["html_url"],
                                 published=rel["published_at"], pre=rel.get("prerelease", False)))
    releases.sort(key=lambda x: x["published"], reverse=True)
    return by_name, langs, releases


# ---------------------------------------------------------------------------
# 横幅
# ---------------------------------------------------------------------------

def typing_timeline(widths_per_line, slot=5.0, type_s=1.4, hold_until=4.1, erase_s=0.45):
    """返回 (keyTimes, 每行 clip 宽度序列, 当前行宽度序列)。离散动画，循环周期 slot*行数。"""
    period = slot * len(widths_per_line)
    events: dict[int, list] = {}  # 时间(毫秒) -> {行号: 宽度}
    for i, cum in enumerate(widths_per_line):
        base, n = i * slot, len(cum) - 1
        for k in range(n + 1):
            events.setdefault(round((base + k * type_s / n) * 1000), {})[i] = cum[k]
        for j, k in enumerate(range(n - 1, -1, -1), start=1):
            events.setdefault(round((base + hold_until + j * erase_s / n) * 1000), {})[i] = cum[k]
    events.setdefault(0, {})
    times = sorted(events)
    state = [0.0] * len(widths_per_line)
    key_times, per_line, active = [], [[] for _ in widths_per_line], []
    for t in times:
        for i, w in events[t].items():
            state[i] = w
        key_times.append(t / 1000 / period)
        for i in range(len(state)):
            per_line[i].append(state[i])
        slot_i = min(int(t / 1000 // slot), len(state) - 1)
        active.append(state[slot_i])
    return key_times, per_line, active, period


def banner_svg(t: dict) -> str:
    W, H = 900, 260
    x0 = 58
    out = [svg_open(W, H, f"你好，我是 {DISPLAY_NAME}")]
    out.append(
        "<defs>"
        f'<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{t["bg1"]}"/><stop offset="1" stop-color="{t["bg2"]}"/></linearGradient>'
        f'<radialGradient id="glow" cx="0.5" cy="0.5" r="0.5">'
        f'<stop offset="0" stop-color="{t["teal"]}" stop-opacity="{t["glow_op"]}"/>'
        f'<stop offset="1" stop-color="{t["teal"]}" stop-opacity="0"/></radialGradient>'
        f'<pattern id="dots" width="18" height="18" patternUnits="userSpaceOnUse">'
        f'<rect x="8" y="8" width="2" height="2" fill="{t["teal"]}" fill-opacity="{t["dots_op"]}"/></pattern>'
        f'<clipPath id="frame"><rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="18"/></clipPath>'
    )
    # 打字动画
    size, base_y = 20, 178
    cum_widths = []
    for line in TYPING_LINES:
        cum = [0.0]
        for ch in line:
            cum.append(cum[-1] + char_w(ch, size))
        cum_widths.append(cum)
    key_times, per_line, active, period = typing_timeline(cum_widths)
    kt = ";".join(f"{k:.4f}" for k in key_times)
    for i, seq in enumerate(per_line):
        vals = ";".join(fmt(v + (1 if v else 0)) for v in seq)
        out.append(f'<clipPath id="type{i}"><rect x="{x0}" y="{base_y - 24}" width="0" height="32">'
                   f'<animate attributeName="width" dur="{fmt(period)}s" repeatCount="indefinite" '
                   f'calcMode="discrete" keyTimes="{kt}" values="{vals}"/></rect></clipPath>')
    out.append("</defs>")

    out.append(f'<g clip-path="url(#frame)">')
    out.append(f'<rect width="{W}" height="{H}" fill="url(#bg)"/>')
    out.append(f'<rect width="{W}" height="{H}" fill="url(#dots)"/>')
    out.append(f'<circle cx="752" cy="132" r="170" fill="url(#glow)"/>')
    out.append("</g>")
    out.append(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="18" fill="none" stroke="{t["border"]}"/>')

    # 左侧文字
    out.append(f'<text x="{x0}" y="78" font-family="{MONO}" font-size="14" fill="{t["teal"]}">'
               f'{escape(USER)}@github:~$ whoami</text>')
    out.append(f'<text x="{x0 - 2}" y="132" font-family="{FONT}" font-size="40" font-weight="700" fill="{t["text"]}">'
               f'你好，我是 <tspan fill="{t["teal"]}">{escape(DISPLAY_NAME)}</tspan></text>')
    for i, line in enumerate(TYPING_LINES):
        out.append(f'<text x="{x0}" y="{base_y}" font-family="{FONT}" font-size="{size}" fill="{t["text"]}" '
                   f'fill-opacity="0.88" clip-path="url(#type{i})">{escape(line)}</text>')
    cursor_x = ";".join(fmt(x0 + 3 + v) for v in active)
    out.append(f'<rect x="{x0 + 3}" y="{base_y - 18}" width="10" height="22" fill="{t["yellow"]}">'
               f'<animate attributeName="x" dur="{fmt(period)}s" repeatCount="indefinite" calcMode="discrete" '
               f'keyTimes="{kt}" values="{cursor_x}"/>'
               f'<animate attributeName="opacity" dur="1s" repeatCount="indefinite" calcMode="discrete" '
               f'keyTimes="0;0.5" values="1;0"/></rect>')

    # 标签
    cx = x0
    for chip in CHIPS:
        w = text_w(chip, 13) + 26
        out.append(f'<rect x="{fmt(cx)}" y="198" width="{fmt(w)}" height="28" rx="14" fill="{t["teal"]}" '
                   f'fill-opacity="0.10" stroke="{t["teal"]}" stroke-opacity="0.38"/>')
        out.append(f'<text x="{fmt(cx + w / 2)}" y="217" text-anchor="middle" font-family="{FONT}" '
                   f'font-size="13" fill="{t["teal"]}">{escape(chip)}</text>')
        cx += w + 10

    # 像素猫
    s, cat_x, cat_y = 6, 672, 46
    cat_w, cat_h = 28 * s, len(CAT) * s
    out.append(f'<rect x="{cat_x + 3 * s}" y="{cat_y + cat_h + 4}" width="{16 * s}" height="6" rx="3" '
               f'fill="#000" fill-opacity="{t["shadow_op"]}"/>')
    out.append(f'<g shape-rendering="crispEdges"><g>'
               f'<animateTransform attributeName="transform" type="translate" dur="2.4s" repeatCount="indefinite" '
               f'calcMode="discrete" keyTimes="0;0.5" values="0 0;0 -3"/>')
    is_eye = lambda r, c: r in EYE_ROWS and c in EYE_COLS
    out.append(pixel_rects(CAT, cat_x, cat_y, s, CAT_PALETTE, skip=is_eye))
    # 眼睛底色（闭眼时露出），睁眼层盖在上面并定时眨眼
    eye_bg = [["D" if is_eye(r, c) else "." for c in range(28)] for r in range(len(CAT))]
    out.append(pixel_rects(["".join(r) for r in eye_bg], cat_x, cat_y, s, CAT_PALETTE))
    closed = ["".join("K" if (r == 9 and c in EYE_COLS) else "." for c in range(28)) for r in range(len(CAT))]
    opened = ["".join(CAT[r][c] if is_eye(r, c) else "." for c in range(28)) for r in range(len(CAT))]
    blink = 'dur="5s" repeatCount="indefinite" calcMode="discrete" keyTimes="0;0.88;0.91;0.94;0.97"'
    out.append(f'<g>{pixel_rects(opened, cat_x, cat_y, s, CAT_PALETTE)}'
               f'<animate attributeName="opacity" {blink} values="1;0;1;0;1"/></g>')
    out.append(f'<g opacity="0">{pixel_rects(closed, cat_x, cat_y, s, CAT_PALETTE)}'
               f'<animate attributeName="opacity" {blink} values="0;1;0;1;0"/></g>')
    out.append("</g></g>")

    # 闪烁的像素星星
    for (sx, sy, color, begin) in [(636, 66, t["teal"], 0), (870, 96, t["yellow"], 0.8), (858, 204, t["teal"], 1.6)]:
        p = 4
        cross = (f'<rect x="{sx}" y="{sy - p}" width="{p}" height="{p * 3}" fill="{color}"/>'
                 f'<rect x="{sx - p}" y="{sy}" width="{p * 3}" height="{p}" fill="{color}"/>')
        out.append(f'<g shape-rendering="crispEdges" opacity="0.3">{cross}'
                   f'<animate attributeName="opacity" dur="2.4s" begin="{begin}s" repeatCount="indefinite" '
                   f'values="0.25;1;0.25"/></g>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# 项目卡片
# ---------------------------------------------------------------------------

def card_svg(p: dict, repo: dict | None, release: dict | None, t: dict) -> str:
    W, H = 420, 150
    stars = (repo or {}).get("stargazers_count", 0)
    lang = (repo or {}).get("language") or ""
    out = [svg_open(W, H, f"{p['cn']} · {p['en']}")]
    out.append(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="{t["card"]}" stroke="{t["border"]}"/>')

    # 像素小图标
    a = p["accent"]
    pattern = ["110", "111", "011"]
    for r, row in enumerate(pattern):
        for c, on in enumerate(row):
            if on == "1":
                out.append(f'<rect x="{24 + c * 5}" y="{26 + r * 5}" width="4" height="4" fill="{a}"/>')

    # 右上角：版本 + Star
    right = W - 24
    star_txt = str(stars)
    sw = text_w(star_txt, 13)
    out.append(f'<text x="{right}" y="40" text-anchor="end" font-family="{FONT}" font-size="13" '
               f'fill="{t["muted"]}">{star_txt}</text>')
    star_cx = right - sw - 10
    out.append(f'<path d="{star_path(star_cx, 35.5, 7)}" fill="{t["yellow"]}"/>')
    block_left = star_cx - 10
    if release:
        tag = release["tag"]
        pw = text_w(tag, 11, mono=True) + 14
        px = block_left - 6 - pw
        out.append(f'<rect x="{fmt(px)}" y="25" width="{fmt(pw)}" height="20" rx="10" fill="{a}" '
                   f'fill-opacity="0.12" stroke="{a}" stroke-opacity="0.45"/>')
        out.append(f'<text x="{fmt(px + pw / 2)}" y="39" text-anchor="middle" font-family="{MONO}" '
                   f'font-size="11" fill="{a}">{escape(tag)}</text>')
        block_left = px

    # 标题
    tx = 48
    tw = text_w(p["cn"], 17, bold=True)
    out.append(f'<text x="{tx}" y="41" font-family="{FONT}" font-size="17" font-weight="700" '
               f'fill="{t["text"]}">{escape(p["cn"])}</text>')
    en_x = tx + tw + 8
    if en_x + text_w(p["en"], 12, mono=True) < block_left - 8:
        out.append(f'<text x="{fmt(en_x)}" y="40" font-family="{MONO}" font-size="12" '
                   f'fill="{t["muted"]}">{escape(p["en"])}</text>')

    # 简介
    for i, line in enumerate(wrap(p["desc"], 13.5, W - 48, 2)):
        out.append(f'<text x="24" y="{74 + i * 22}" font-family="{FONT}" font-size="13.5" '
                   f'fill="{t["text"]}" fill-opacity="0.78">{escape(line)}</text>')

    # 底部：语言 + 标签
    x = 24
    if lang:
        out.append(f'<circle cx="{x + 5}" cy="123" r="5" fill="{LANG_COLORS.get(lang, OTHER_COLOR)}"/>')
        out.append(f'<text x="{x + 16}" y="127.5" font-family="{FONT}" font-size="12" '
                   f'fill="{t["muted"]}">{escape(lang)}</text>')
        x += 16 + text_w(lang, 12) + 14
    for tag in p["tags"]:
        w = text_w(tag, 11.5) + 18
        out.append(f'<rect x="{fmt(x)}" y="112" width="{fmt(w)}" height="21" rx="10.5" fill="{t["pill"]}"/>')
        out.append(f'<text x="{fmt(x + w / 2)}" y="126.5" text-anchor="middle" font-family="{FONT}" '
                   f'font-size="11.5" fill="{t["muted"]}">{escape(tag)}</text>')
        x += w + 6
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# 联系方式徽章
# ---------------------------------------------------------------------------

def contact_svg(c: dict, t: dict) -> str:
    H, pad, icon, gap, size = 36, 16, 16, 9, 14
    W = round(pad + icon + gap + text_w(c["text"], size) + pad)
    label = {"mail": "邮箱", "x": "X"}[c["kind"]] + "：" + c["text"]
    out = [svg_open(W, H, label)]
    out.append(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="{H / 2 - 0.5}" '
               f'fill="{t["card"]}" stroke="{t["border"]}"/>')
    ix, iy = pad, (H - icon) / 2
    if c["kind"] == "mail":
        out.append(f'<g fill="none" stroke="{t["teal"]}" stroke-width="1.6" stroke-linejoin="round">'
                   f'<rect x="{ix + 0.8}" y="{fmt(iy + 2.3)}" width="14.4" height="11.4" rx="2"/>'
                   f'<path d="M{ix + 1.5} {fmt(iy + 3.5)} L{ix + 8} {fmt(iy + 8.6)} L{ix + 14.5} {fmt(iy + 3.5)}"/></g>')
    else:
        out.append(f'<g stroke="{t["text"]}" stroke-linecap="square">'
                   f'<path d="M{ix + 1.5} {fmt(iy + 1.5)} L{ix + 14.5} {fmt(iy + 14.5)}" stroke-width="2.6"/>'
                   f'<path d="M{ix + 14.5} {fmt(iy + 1.5)} L{ix + 1.5} {fmt(iy + 14.5)}" stroke-width="1.3"/></g>')
    out.append(f'<text x="{ix + icon + gap}" y="{fmt(H / 2 + 5)}" font-family="{FONT}" font-size="{size}" '
               f'fill="{t["text"]}">{escape(c["text"])}</text>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# 数据卡片
# ---------------------------------------------------------------------------

def stats_svg(repos: dict, langs: dict, releases: list, t: dict) -> str:
    W, H = 860, 180
    out = [svg_open(W, H, f"{USER} 的 GitHub 数据")]
    out.append(f'<rect x="0.5" y="0.5" width="{W - 1}" height="{H - 1}" rx="12" fill="{t["card"]}" stroke="{t["border"]}"/>')
    out.append(f'<text x="28" y="40" font-family="{MONO}" font-size="13" fill="{t["teal"]}">$ {escape(USER)} --stats</text>')

    metrics = [
        (len(repos), "开源项目"),
        (sum(r.get("stargazers_count", 0) for r in repos.values()), "累计 Star"),
        (len(releases), "发布版本"),
    ]
    for i, (num, label) in enumerate(metrics):
        x = 28 + i * 128
        out.append(f'<text x="{x}" y="98" font-family="{FONT}" font-size="36" font-weight="700" '
                   f'fill="{t["text"]}">{num}</text>')
        out.append(f'<text x="{x + 1}" y="124" font-family="{FONT}" font-size="13" fill="{t["muted"]}">{label}</text>')
    out.append(f'<text x="28" y="156" font-family="{FONT}" font-size="12" fill="{t["muted"]}" fill-opacity="0.8">'
               f'只统计公开仓库，每天自动刷新</text>')

    out.append(f'<line x1="430" y1="28" x2="430" y2="152" stroke="{t["border"]}"/>')

    # 语言占比
    lx, bar_w = 462, 370
    out.append(f'<text x="{lx}" y="40" font-family="{FONT}" font-size="13" fill="{t["muted"]}">常用语言 · 按代码量</text>')
    total = sum(langs.values()) or 1
    ranked = sorted(langs.items(), key=lambda kv: kv[1], reverse=True)
    top = ranked[:5]
    other = total - sum(n for _, n in top)
    items = [(k, n, LANG_COLORS.get(k, OTHER_COLOR)) for k, n in top]
    if other > 0 and langs:
        items.append(("其他", other, OTHER_COLOR))
    out.append(f'<defs><clipPath id="bar"><rect x="{lx}" y="54" width="{bar_w}" height="10" rx="5"/></clipPath></defs>')
    out.append(f'<rect x="{lx}" y="54" width="{bar_w}" height="10" rx="5" fill="{t["track"]}"/>')
    out.append('<g clip-path="url(#bar)">')
    x = lx
    for i, (_, n, color) in enumerate(items):
        w = bar_w * n / total
        gap = 2 if i < len(items) - 1 else 0
        out.append(f'<rect x="{fmt(x)}" y="54" width="{fmt(max(w - gap, 0))}" height="10" fill="{color}"/>')
        x += w
    out.append("</g>")
    for i, (name, n, color) in enumerate(items):
        col, row = i % 2, i // 2
        ix, iy = lx + col * 190, 98 + row * 26
        pct = n / total * 100
        out.append(f'<circle cx="{ix + 5}" cy="{iy - 4.5}" r="5" fill="{color}"/>')
        out.append(f'<text x="{ix + 16}" y="{iy}" font-family="{FONT}" font-size="13" fill="{t["text"]}">{escape(name)}</text>')
        out.append(f'<text x="{fmt(ix + 16 + text_w(name, 13) + 8)}" y="{iy}" font-family="{MONO}" font-size="12" '
                   f'fill="{t["muted"]}">{pct:.1f}%</text>')
    out.append("</svg>")
    return "".join(out)


# ---------------------------------------------------------------------------
# README 自动区块
# ---------------------------------------------------------------------------

def releases_md(releases: list, limit: int = 5) -> str:
    names = {p["repo"]: p for p in FEATURED}
    lines = []
    for rel in releases[:limit]:
        p = names.get(rel["repo"])
        title = p["en"] if p else rel["repo"]
        note = f" · {p['cn']}" if p else ""
        day = datetime.fromisoformat(rel["published"].replace("Z", "+00:00")).astimezone(CST).date()
        pre = "（预览版）" if rel["pre"] else ""
        lines.append(f"- `{day}` [**{title}** {rel['tag']}]({rel['url']}){note}{pre}")
    return "\n".join(lines) if lines else "- 还没有发布记录"


def update_readme(block: str) -> None:
    if not README.exists():
        return
    text = README.read_text(encoding="utf-8")
    new = re.sub(r"(<!--RELEASES:START-->).*?(<!--RELEASES:END-->)",
                 lambda m: m.group(1) + "\n" + block + "\n" + m.group(2), text, flags=re.S)
    if new != text:
        README.write_text(new, encoding="utf-8")


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8")
        print("更新", path.relative_to(ROOT))


def main() -> None:
    assert all(len(r) == 28 for r in CAT), "像素猫每行必须是 28 格"
    repos, langs, releases = fetch()
    missing = [p["repo"] for p in FEATURED if p["repo"] not in repos]
    if not repos or missing:  # 数据不完整时直接失败，不提交降级结果
        sys.exit(f"GitHub 数据不完整，缺少仓库：{missing or '全部'}")
    latest = {}
    for rel in releases:
        latest.setdefault(rel["repo"], rel)
    for name, t in THEMES.items():
        write(ASSETS / f"banner-{name}.svg", banner_svg(t))
        write(ASSETS / f"stats-{name}.svg", stats_svg(repos, langs, releases, t))
        for c in CONTACTS:
            write(ASSETS / f"contact-{c['kind']}-{name}.svg", contact_svg(c, t))
        for p in FEATURED:
            write(ASSETS / "cards" / f"{p['repo']}-{name}.svg",
                  card_svg(p, repos.get(p["repo"]), latest.get(p["repo"]), t))
    update_readme(releases_md(releases))


if __name__ == "__main__":
    main()
