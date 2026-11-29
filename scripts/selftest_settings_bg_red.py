#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_settings_bg.py 的反向验证：证明每条断言真的能失败。

## 为什么

"文字重叠"这类缺陷只有真机能看见，静态断言是唯一防线。全绿不等于
有效 —— 正则写歪、锚点打在注释上、或根本没匹配到却碰巧通过，
这些都会让门禁变成摆设。这里逐条注入缺陷，要求对应断言变红。

注入在**内存**里做（字符串 mutate），不碰磁盘上的真实源码：
每条断言只依赖源码文本，不依赖文件系统状态。

用法: python3 scripts/selftest_settings_bg_red.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from verify_settings_bg import check, strip_comments  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

BLACK_LINE = "            Color.black.ignoresSafeArea()"


def load() -> tuple[str, str, str]:
    settings = strip_comments(open(
        os.path.join(ROOT, "UnCast", "Views", "SettingsView.swift"),
        encoding="utf-8").read())
    home = strip_comments(open(
        os.path.join(ROOT, "UnCast", "Views", "HomeView.swift"),
        encoding="utf-8").read())
    app = strip_comments(open(
        os.path.join(ROOT, "UnCast", "App", "UnCastApp.swift"),
        encoding="utf-8").read())
    return settings, home, app


def run(label: str, mutate=None, expect: str = "") -> bool:
    """mutate 返回 (settings, home, app) 或 None 表示只跑基线。"""
    settings, home, app = load()
    if mutate is not None:
        settings, home, app = mutate(settings, home, app)
    fails = check(settings, home, app)
    hit = any(expect in f for f in fails) if expect else False
    detail = (f"命中「{expect}」" if hit
              else f"未命中预期（报出: {fails[:2] if fails else '无'}）")
    print(f"[{'PASS' if hit else 'FAIL'}] {label}  ({detail})")
    return hit


def main() -> int:
    settings, home, app = load()
    base = check(settings, home, app)
    print(f"[基线] fails={len(base)}")
    if base:
        print("基线不绿，无法做反向验证")
        for f in base:
            print("  -", f)
        return 1

    ok = True

    # S1: 删掉 SettingsView 的不透明底层（回放本次用户报的缺陷本身）
    def m_s1(s: str, h: str, a: str):
        return s.replace(BLACK_LINE + "\n", "", 1), h, a
    ok &= run("S1 SettingsView 删不透明底层（文字重叠缺陷回放）",
              m_s1, "SettingsView 缺少不透明底层")

    # S2: 黑底挪到 NavigationView 之后（整页盖成纯黑）
    def m_s2(s: str, h: str, a: str):
        s = s.replace(BLACK_LINE + "\n", "", 1)
        nav = s.find("NavigationView {")
        if nav < 0:
            return s, h, a
        at = s.find("\n", nav) + 1
        return s[:at] + BLACK_LINE + "\n" + s[at:], h, a
    ok &= run("S2 黑底画在 NavigationView 之后（盖成纯黑）",
              m_s2, "不透明底层画在 NavigationView 之后")

    # S3: 用 Color.clear 占位（假修复：写了背景但实际透明）
    def m_s3(s: str, h: str, a: str):
        return s.replace("Color.black.ignoresSafeArea()",
                         "Color.clear.ignoresSafeArea()", 1), h, a
    ok &= run("S3 用 Color.clear 占位当背景",
              m_s3, "Color.clear")

    # S4: LogView 的不透明底层被删（修一半比不修更误导）
    def m_s4(s: str, h: str, a: str):
        log_idx = s.find("struct LogView")
        head, tail = s[:log_idx], s[log_idx:]
        return head + tail.replace(
            "Color.black.ignoresSafeArea()", "Color.clear", 1), h, a
    ok &= run("S4 LogView 删不透明底层",
              m_s4, "LogView 缺少不透明底层")

    # S5: HomeView 背景不再铺满安全区
    def m_s5(s: str, h: str, a: str):
        return s, h.replace(".ignoresSafeArea()", "", 1), a
    ok &= run("S5 HomeView 背景丢 ignoresSafeArea",
              m_s5, "HomeView 背景未铺满安全区")

    # S6: 设置入口退回 overlay 半屏叠加（重叠的另一条路径）
    def m_s6(s: str, h: str, a: str):
        return s, h, a.replace(
            "fullScreenCover(isPresented: $showSettings)",
            "overlay(if showSettings) { SettingsView() }", 1)
    ok &= run("S6 设置入口退回 overlay 半屏叠加",
              m_s6, "设置页入口不是 fullScreenCover")

    print(f"\n[还原后基线] fails={len(check(*load()))}")
    ok &= len(check(*load())) == 0

    print("\n结论:", "背景门禁有效（能红能绿）" if ok else "存在装饰断言，必须修")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())