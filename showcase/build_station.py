#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
把一份 Markdown 结项文档构建成「单文件阅读站」。

与 agri 的 build_demo.py 是同一个套路（内联主题、内联内容、自检后输出到 docs/），
区别是：这里不含数据与图表，只有正文 + 目录，产物因此只有几十 KB。

用法：
    python build_station.py
    python build_station.py --md 结项与OPC研究-合并版.md --out docs/index.html
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMPLATE = ROOT / "web" / "index.html"
THEME = ROOT / "web" / "themes" / "editorial.css"
DEFAULT_MD = ROOT / "结项与OPC研究-合并版.md"
DEFAULT_OUT = ROOT / "docs" / "index.html"

THEME_LINK = '<link rel="stylesheet" href="themes/editorial.css">'


def render_markdown(text: str) -> str:
    try:
        from markdown_it import MarkdownIt
    except ImportError:
        raise SystemExit("[x] 需要 markdown-it-py：pip install markdown-it-py")
    md = MarkdownIt("commonmark", {"html": False}).enable("table").enable("strikethrough")
    return md.render(text)


def add_anchors_and_toc(html: str) -> tuple[str, str]:
    """给 h2/h3 加 id，并生成嵌套目录。"""
    toc: list[str] = []
    seq = {"n": 0}

    def repl(m: re.Match) -> str:
        level, inner = m.group(1), m.group(2)
        seq["n"] += 1
        sid = "sec-%d" % seq["n"]
        # 目录文字：去掉行内 HTML 标签
        plain = re.sub(r"<[^>]+>", "", inner).strip()
        if level == "2":
            toc.append('<a href="#%s">%s</a>' % (sid, plain))
        else:
            toc.append('<a class="lv3" href="#%s">%s</a>' % (sid, plain))
        return '<h%s id="%s">%s</h%s>' % (level, sid, inner, level)

    html = re.sub(r"<h([23])>(.*?)</h\1>", repl, html, flags=re.S)
    return html, "\n".join(toc)


def build(md_path: Path, out_path: Path) -> str:
    if not md_path.exists():
        raise SystemExit("[x] 找不到源文档：%s" % md_path)
    if not TEMPLATE.exists():
        raise SystemExit("[x] 找不到模板：%s" % TEMPLATE)

    body, toc = add_anchors_and_toc(render_markdown(md_path.read_text(encoding="utf-8")))
    html = TEMPLATE.read_text(encoding="utf-8")

    if "<!--CONTENT-->" not in html:
        raise SystemExit("[x] 模板缺少 <!--CONTENT--> 占位")
    html = html.replace("<!--CONTENT-->", body, 1)

    # 目录注入（保留 nav 里的「目录」标题）
    html = re.sub(r'(<nav class="toc" id="toc"><div class="t">目录</div>)(</nav>)',
                  lambda m: m.group(1) + toc + m.group(2), html, count=1)

    # 内联主题
    if THEME_LINK in html:
        if not THEME.exists():
            raise SystemExit("[x] 缺少主题文件：%s" % THEME)
        html = html.replace(THEME_LINK, "<style>\n%s\n</style>" % THEME.read_text(encoding="utf-8"))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    (out_path.parent / ".nojekyll").write_text("", encoding="utf-8")
    return html


def self_check(html: str) -> list[str]:
    problems = []
    outside = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.S | re.I)
    outside = re.sub(r"<script[^>]*>.*?</script>", "", outside, flags=re.S | re.I)
    if re.search(r"<script[^>]+src=", outside):
        problems.append("仍有外链脚本")
    if re.search(r"<link[^>]+rel=[\"']stylesheet", outside):
        problems.append("仍有外链样式表")
    for cdn in ("cdn.jsdelivr", "cdnjs.cloudflare", "unpkg.com"):
        if cdn in outside:
            problems.append("仍引用 CDN：%s" % cdn)
    if 'id="doc"' not in html:
        problems.append("正文容器缺失")
    if "<h2 id=\"sec-" not in html:
        problems.append("正文未渲染（没有 h2 锚点）")
    size_mb = len(html.encode("utf-8")) / 1024 / 1024
    if size_mb > 1.5:
        problems.append("体积 %.2f MB 偏大" % size_mb)
    return problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="构建单文件阅读站")
    ap.add_argument("--md", default=str(DEFAULT_MD))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args(argv)

    md_path, out_path = Path(args.md), Path(args.out)
    print("[*] 源文档：%s（%.1f KB）" % (md_path.name, md_path.stat().st_size / 1024 if md_path.exists() else 0))

    html = build(md_path, out_path)
    problems = self_check(html)
    size_kb = len(html.encode("utf-8")) / 1024
    print("[*] 产物：%s（%.0f KB）" % (out_path, size_kb))

    if problems:
        print("[!] 自检未通过：")
        for p in problems:
            print("    - %s" % p)
        return 1

    # 统计
    h2 = len(re.findall(r"<h2 ", html))
    h3 = len(re.findall(r"<h3>", html))
    tables = len(re.findall(r"<table>", html))
    print("[✓] 自检通过：无外链、无 CDN；h2 %d / h3 %d / 表格 %d" % (h2, h3, tables))
    print("    本地双击 %s 即可打开；发布选 main /docs" % out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
