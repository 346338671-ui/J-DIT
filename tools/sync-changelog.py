#!/usr/bin/env python3
"""把仓库根 CHANGELOG.md / CHANGELOG.en.md（单一事实源）注入 Workbench HTML 内嵌副本。

Inject the repo-root CHANGELOG.md / CHANGELOG.en.md (single source of truth)
into the embedded copies inside the Workbench HTML.

Workbench 是单文件 HTML、离线打开也要能看更新日志，所以内容内嵌在
JDIT_CHANGELOG_MD / JDIT_CHANGELOG_EN_MD 常量里，界面按语言档显示对应版本
（双语档中英连排）；这两份副本不手工维护，改完 CHANGELOG 跑本脚本重新生成。
tests/test_changelog.py 会校验两份内嵌内容与源文件一致，忘了跑脚本测试会红。

The Workbench is a single HTML file and must show the changelog offline, so
both editions live in the JDIT_CHANGELOG_MD / JDIT_CHANGELOG_EN_MD constants
and the UI picks by language tier (bilingual shows both). Never hand-edit the
embedded copies; rerun this script after editing either changelog.
tests/test_changelog.py verifies both copies match their sources.
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = ROOT / 'workbench' / 'J-DIT_Workbench.html'
TARGETS = [
    (ROOT / 'CHANGELOG.md', '/*__JDIT_CHANGELOG_START__*/',
     '/*__JDIT_CHANGELOG_END__*/'),
    (ROOT / 'CHANGELOG.en.md', '/*__JDIT_CHANGELOG_EN_START__*/',
     '/*__JDIT_CHANGELOG_EN_END__*/'),
]


def main():
    html = HTML.read_text(encoding='utf-8')
    new_html = html
    for changelog, start, end in TARGETS:
        md = changelog.read_text(encoding='utf-8')
        pattern = re.compile(re.escape(start) + r'.*?' + re.escape(end), re.S)
        if not pattern.search(new_html):
            print('HTML 里找不到更新日志注入标记 %s，先确认内嵌常量存在'
                  ' / changelog injection marker %s not found in HTML'
                  % (start, start), file=sys.stderr)
            return 1
        injected = start + ' ' + json.dumps(md, ensure_ascii=False) + ' ' + end
        new_html = pattern.sub(lambda _: injected, new_html, count=1)
        print('已把 %s（%d 字节）注入 Workbench HTML'
              ' / injected %s (%d bytes) into Workbench HTML'
              % (changelog.name, len(md.encode('utf-8')),
                 changelog.name, len(md.encode('utf-8'))))
    if new_html == html:
        print('更新日志内嵌副本已是最新，无需注入'
              ' / embedded changelog copies already up to date')
        return 0
    HTML.write_text(new_html, encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
