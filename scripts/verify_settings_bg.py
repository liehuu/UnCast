#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""全屏页面不透明背景校验。

## 为什么需要这一层

2026-11-29 用户回报：点设置后，**设置页文字与首页文字重叠**。

根因（源码已核实）：
- `RootView`（UnCastApp.swift）用 `fullScreenCover` 呈现 `SettingsView` / `LogView`；
- tvOS 的 `List` / `NavigationView` 自带**半透明**背景，`fullScreenCover`
  容器也不额外加不透明遮罩；
- `LogView` 的根视图有 `Color.black.ignoresSafeArea()` 兜底，
  `SettingsView` **没有** —— 于是首页的文字直接透出来，两页叠在一起。
- 这个缺陷编译、运行都不报错，只有真机上肉眼能看出来。

## 判据

1. `SettingsView` 必须有 `Color.black.ignoresSafeArea()` 不透明底层；
2. 该底层必须在 `NavigationView` **之前**（ZStack 底层）—— 挪到后面
   整页会被盖成纯黑，那是另一种坏；
3. 不许用 `Color.clear` 占位（那是"看起来写了背景、实际没挡"的假修复）；
4. `LogView` 同规（防止改一个漏一个，修一半比不修更误导）；
5. `HomeView` 背景铺满安全区；
6. 设置入口仍是 `fullScreenCover`（退回 overlay 半屏叠加会重现重叠）。

每条断言都能失败 —— scripts/selftest_settings_bg_red.py 逐条注入验证。

用法: python3 scripts/verify_settings_bg.py
"""
from __future__ import annotations

import re
import sys

SETTINGS = "UnCast/Views/SettingsView.swift"
LOGS = "UnCast/Views/SettingsView.swift"          # LogView 与 SettingsView 同文件
HOME = "UnCast/Views/HomeView.swift"
APP = "UnCast/App/UnCastApp.swift"


def strip_comments(src: str) -> str:
    """去掉 // 与 /* */ 注释，保留字符串字面量与换行结构。

    与 verify_player.py 同一套状态机逻辑：Swift 字符串插值里可能有
    "//"、URL 里有 "https://"，裸正则切注释会误伤字符串内容。
    """
    out: list[str] = []
    i, n = 0, len(src)
    in_str = in_multiline = in_line = in_block = False
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if in_line:
            if c == "\n":
                in_line = False
                out.append(c)
            i += 1
            continue
        if in_block:
            if c == "*" and nxt == "/":
                in_block = False
                i += 2
                continue
            if c == "\n":
                out.append(c)
            i += 1
            continue
        if in_multiline:
            if src[i:i + 3] == '"""':
                in_multiline = False
                out.append('"""')
                i += 3
                continue
            out.append(c)
            i += 1
            continue
        if in_str:
            out.append(c)
            if c == "\\":
                out.append(nxt)
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == "/" and nxt == "/":
            in_line = True
            i += 2
            continue
        if c == "/" and nxt == "*":
            in_block = True
            i += 2
            continue
        if src[i:i + 3] == '"""':
            in_multiline = True
            out.append('"""')
            i += 3
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def extract_block(src: str, start_idx: int) -> str:
    """从 start_idx 起（或其后的第一个 '{'）按花括号配平取出整块。"""
    brace = src.find("{", start_idx)
    if brace < 0:
        return ""
    depth = 0
    for i in range(brace, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[brace:i + 1]
    return ""


def body_of(src: str, signature: str) -> str:
    idx = src.find(signature)
    if idx < 0:
        return ""
    return extract_block(src, idx)


def check(settings_src: str, home_src: str, app_src: str) -> list[str]:
    """返回失败项列表（空 = 全部通过）。

    剥注释在调用方做；这里拿到的已经是 cleaned 视图。
    """
    fails: list[str] = []

    settings = body_of(settings_src, "struct SettingsView")
    logs = body_of(settings_src, "struct LogView")
    home = body_of(home_src, "struct HomeView")

    black_line = re.compile(r"Color\.black\s*\.ignoresSafeArea\(\)")

    # 1. SettingsView 不透明底层存在
    if not settings:
        fails.append("找不到 SettingsView 结构体")
    else:
        hit = black_line.search(settings)
        if hit is None:
            fails.append("SettingsView 缺少不透明底层 Color.black.ignoresSafeArea()"
                         "（tvOS List/NavigationView 背景半透明，会透出首页）")
        # 2. 顺序：黑底必须画在 NavigationView 之前（ZStack 底层）
        if hit is not None:
            nav_pos = settings.find("NavigationView")
            if nav_pos < 0:
                fails.append("SettingsView 里找不到 NavigationView（结构被改坏？）")
            elif hit.start() > nav_pos:
                fails.append("SettingsView 的不透明底层画在 NavigationView 之后"
                             "（会把整个设置页盖成纯黑）")
        # 3. 不许用 Color.clear 占位
        if "Color.clear" in settings:
            fails.append("SettingsView 出现 Color.clear（透明占位挡不住背后的首页）")

    # 4. LogView 同规
    if not logs:
        fails.append("找不到 LogView 结构体")
    elif black_line.search(logs) is None:
        fails.append("LogView 缺少不透明底层 Color.black.ignoresSafeArea()")

    # 5. HomeView 背景铺满安全区
    if not home:
        fails.append("找不到 HomeView 结构体")
    elif "ignoresSafeArea" not in home:
        fails.append("HomeView 背景未铺满安全区（ignoresSafeArea 丢失）")

    # 6. 设置入口仍是 fullScreenCover，不许退回 overlay 半屏叠加
    if "fullScreenCover(isPresented: $showSettings)" not in app_src:
        fails.append("设置页入口不是 fullScreenCover（退回半屏叠加会重现文字重叠）")

    return fails


def main() -> int:
    try:
        settings_src = strip_comments(
            open(SETTINGS, encoding="utf-8").read())
    except FileNotFoundError:
        print(f"找不到 {SETTINGS}")
        return 2
    try:
        home_src = strip_comments(open(HOME, encoding="utf-8").read())
    except FileNotFoundError:
        print(f"找不到 {HOME}")
        return 2
    try:
        app_src = strip_comments(open(APP, encoding="utf-8").read())
    except FileNotFoundError:
        print(f"找不到 {APP}")
        return 2

    fails = check(settings_src, home_src, app_src)

    total = 6
    passed = total - len(fails)
    print(f"全屏页面不透明背景校验: {passed}/{total}")
    if fails:
        print("失败项:")
        for f in fails:
            print("  -", f)
        print("\n全屏页面背景校验: FAIL")
        return 1
    print("全屏页面背景校验: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())