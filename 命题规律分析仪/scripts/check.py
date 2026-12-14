#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
命题规律分析仪 · 输出合规校验脚本 (check.py) v0.3

对 Skill 产出文本做合规自检。分两级：
  【阻断 FAIL】命中即输出失效，必须修改后重生成：
    1. 禁用词（版权/监管红线）
    2. 出卷产出缺核验标记（含题目但无"需教师核验/原创"声明）
  【提示 WARN】仅作人工复核提醒，不阻断（避免误伤正常原创题）：
    3. 疑似原题全文（开头短语特征，原创/抄录共用，无法据此判定）
    4. 实质雷同预警（同一 distinctive 开头重复出现）

设计说明：
  真正的防抄依赖三点结构性保障——(a) Skill 不内置任何真题库；
  (b) 生成方法论强制"约束规格驱动原创，不抽样真题"；
  (c) 产出附"需教师核验"声明。字面开头匹配无法区分原创与抄录，
  若作为硬拦截会误伤每一份正常原创卷，故降级为 WARN。

用法：
  python check.py <file.md>
  cat output.md | python check.py
退出码：0=通过(仅 WARN 或全清), 1=存在阻断级违规
"""
import sys
import re

# ---- 禁用词（与 references/compliance.md 保持一致）【阻断】----
BANNED_WORDS = [
    "押题", "押宝", "押中", "必考", "保证提分", "提分",
    "秒杀", "密卷", "内部卷", "培训", "刷题",
    "真题出售", "答案打包", "绝密",
]

# ---- 疑似原题全文特征（启发式，原创/抄录共用，无法据此判定）【提示】----
ORIGINAL_TEXT_PATTERNS = [
    r"已知函数\s*[\u4e00-\u9fa5A-Za-z]*(f|g|F|G)\s*\([xX]\)\s*=",
    r"设函数\s*[\u4e00-\u9fa5A-Za-z]*(f|g|F|G)\s*\([xX]\)\s*=",
    r"曲线\s*y\s*=\s*[^，。]{2,40}过点",
    r"求证[：:].{4,60}",
    r"若.*则.*[（(]?\d{1,2}[分分][）)]?",
]

# ---- 出卷产出标记（缺则【阻断】）----
VERIFY_MARKERS = ["需教师核验", "原创", "以官方为准"]


def check_text(text):
    blocking = []   # 阻断级
    advisory = []   # 提示级

    # 1. 禁用词（阻断）
    for w in BANNED_WORDS:
        if w in text:
            blocking.append(("禁用词", w))

    # 2. 出卷产出缺核验标记（阻断）
    has_problem = ("【题" in text) or ("答案：" in text) or ("解析：" in text)
    if has_problem and not any(mk in text for mk in VERIFY_MARKERS):
        blocking.append(("缺核验标记", "含题目但无'需教师核验/原创/以官方为准'声明"))

    # 3. 疑似原题全文（提示，不阻断）
    for pat in ORIGINAL_TEXT_PATTERNS:
        for m in re.finditer(pat, text):
            snippet = m.group(0)
            advisory.append(("疑似原题全文(需人工复核)", snippet[:40] + ("..." if len(snippet) > 40 else "")))

    # 4. 实质雷同预警（提示，不阻断）
    openers = [m.group(0) for pat in ORIGINAL_TEXT_PATTERNS for m in re.finditer(pat, text)]
    seen = {}
    for op in openers:
        key = op[:12]
        seen[key] = seen.get(key, 0) + 1
    for key, cnt in seen.items():
        if cnt > 1:
            advisory.append(("实质雷同预警(需人工复核)", "相同题面开头重复 %d 次：%s" % (cnt, key)))

    return blocking, advisory


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1], "r", encoding="utf-8") as f:
            text = f.read()
    else:
        text = sys.stdin.read()

    blocking, advisory = check_text(text)

    if blocking:
        print("FAIL: 发现 %d 处阻断级问题，必须修改后重生成：\n" % len(blocking))
        for kind, detail in blocking:
            print("  [阻断·%s] %s" % (kind, detail))
        if advisory:
            print("\n以下提示级问题不阻断，但建议人工复核：")
            for kind, detail in advisory:
                print("  [提示·%s] %s" % (kind, detail))
        sys.exit(1)
    else:
        if advisory:
            print("PASS(含提示): 无阻断级违规。以下提示级问题需人工复核，不阻断：\n")
            for kind, detail in advisory:
                print("  [提示·%s] %s" % (kind, detail))
        else:
            print("PASS: 输出合规，无阻断级违规，未命中禁用词/缺标记。")
        sys.exit(0)


if __name__ == "__main__":
    main()
