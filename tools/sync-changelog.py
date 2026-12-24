#!/usr/bin/env python3
"""把仓库根 CHANGELOG.md（单一事实源）注入 Workbench HTML 内嵌副本。

Workbench 是单文件 HTML、离线打开也要能看更新日志，所以内容内嵌在
JDIT_CHANGELOG_MD 常量里；这份副本不手工维护，改完 CHANGELOG.md 跑本脚本
重新生成。tests/test_changelog.py 会校验内嵌内容与 CHANGELOG.md 一致，
忘了跑脚本测试会红。
"""
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / 'CHANGELOG.md'
HTML = ROOT / 'workbench' / 'J-DIT_Workbench.html'
START = '/*__JDIT_CHANGELOG_START__*/'
END = '/*__JDIT_CHANGELOG_END__*/'


def main():
    md = CHANGELOG.read_text(encoding='utf-8')
    html = HTML.read_text(encoding='utf-8')
    pattern = re.compile(re.escape(START) + r'.*?' + re.escape(END), re.S)
    if not pattern.search(html):
        print('HTML 里找不到更新日志注入标记，先确认 JDIT_CHANGELOG_MD 常量存在', file=sys.stderr)
        return 1
    injected = START + ' ' + json.dumps(md, ensure_ascii=False) + ' ' + END
    new_html = pattern.sub(lambda _: injected, html, count=1)
    if new_html == html:
        print('更新日志内嵌副本已是最新，无需注入')
        return 0
    HTML.write_text(new_html, encoding='utf-8')
    print('已把 CHANGELOG.md（%d 字节）注入 Workbench HTML' % len(md.encode('utf-8')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
