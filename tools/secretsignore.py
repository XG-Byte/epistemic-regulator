# -*- coding: utf-8 -*-
""".secretsignore 的唯一解析实现（Python 侧）。

规则：
  * 每行一条；空行与 # 注释忽略
  * 默认按**行内字面子串**匹配
  * 以 re: 开头则当正则（re.search）
  * 命中任一规则即"放行该行"

 PowerShell 侧有一份同语义实现 tools/secretsignore.ps1，
 两者由 tests/test_secretsignore_contract.py 做逐条比对。
"""
from __future__ import annotations

import os
import re
import sys

DEFAULT_PATH = ".secretsignore"


def load(path: str = DEFAULT_PATH):
    """返回 (字面量列表, 正则列表)。文件不存在时两者皆空。"""
    literals, regexes = [], []
    if path and os.path.exists(path):
        # utf-8-sig：容忍编辑器加的 BOM，否则第一条规则会带上 \ufeff
        with open(path, encoding="utf-8-sig") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("re:"):
                    regexes.append(re.compile(line[3:]))
                else:
                    literals.append(line)
    return literals, regexes


def allowed(text: str, matchers=None, path: str = DEFAULT_PATH) -> bool:
    literals, regexes = matchers if matchers is not None else load(path)
    if any(x in text for x in literals):
        return True
    return any(rx.search(text) for rx in regexes)


def verdicts(texts, matchers=None, path: str = DEFAULT_PATH):
    return [allowed(t, matchers, path) for t in texts]


def main(argv) -> int:
    """--probe-file <f>：逐行输出 1/0（与 PS 版输出格式一致，便于比对）。"""
    path = DEFAULT_PATH
    probe = None
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--ignore" and args:
            path = args.pop(0)
        elif a == "--probe-file" and args:
            probe = args.pop(0)
        elif a == "--probe" and args:
            probe = args.pop(0)
        else:
            print("用法: secretsignore.py [--ignore F] --probe-file F | --probe TEXT")
            return 2

    literals, regexes = load(path)
    if probe and os.path.exists(probe):
        with open(probe, encoding="utf-8-sig") as fh:
            texts = [ln.rstrip("\n") for ln in fh]
    elif probe is not None:
        texts = [probe]
    else:
        texts = [ln.rstrip("\n") for ln in sys.stdin]

    for t in texts:
        print("1" if allowed(t, (literals, regexes)) else "0")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
