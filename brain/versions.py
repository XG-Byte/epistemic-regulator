# -*- coding: utf-8 -*-
"""版本号的解析与比较。

规范类文档的「新旧」必须看**文档自己声明的版本**，而不是文件 mtime ——
否则别人改一下旧文件，它就会被当成最新版，知识库被静默回滚。

支持：2024-11 / 2021 / v2 / 1.10.3 / 2024.11
比较规则：按非字母数字切成段，数字段按数值比，字符串段按字典序比。
"""
from __future__ import annotations

import re

_PATTERNS = (
    r"版本[号]?\s*[:：]\s*([0-9][\w.\-]*)",
    r"(?:version|rev(?:ision)?)\s*[:：]?\s*v?([0-9][\w.\-]*)",
    r"^\s*v(\d+(?:\.\d+)*)\s*$",
)

_EMPTY = ("", None)


def extract_version(text: str) -> str:
    """从正文里抠出版本号；找不到返回空串。"""
    if not text:
        return ""
    head = text[:2000]
    for pattern in _PATTERNS:
        m = re.search(pattern, head, re.I | re.M)
        if m:
            return m.group(1).strip().strip(".-")
    return ""


def parse_version(value) -> tuple:
    """切段：'2024-11' -> (2024, 11)；'v1.10' -> ('v', 1, 10)? 不，去掉 v。"""
    s = str(value or "").strip()
    if not s:
        return ()
    s = re.sub(r"^[vV]", "", s)
    parts = []
    for token in re.split(r"[^0-9A-Za-z]+", s):
        if not token:
            continue
        if token.isdigit():
            parts.append((0, int(token)))
        else:
            parts.append((1, token.lower()))
    return tuple(parts)


def compare_versions(a, b) -> int:
    """a<b → -1，a==b → 0，a>b → 1。缺版本的一侧按最小处理。"""
    pa, pb = parse_version(a), parse_version(b)
    n = max(len(pa), len(pb))
    for i in range(n):
        x = pa[i] if i < len(pa) else (0, 0)
        y = pb[i] if i < len(pb) else (0, 0)
        if x == y:
            continue
        # 数字段优先于字符串段；同类型直接比
        if x[0] != y[0]:
            return -1 if x[0] < y[0] else 1
        return -1 if x[1] < y[1] else 1
    return 0


def describe(a, b) -> str:
    c = compare_versions(a, b)
    arrow = "=" if c == 0 else (">" if c > 0 else "<")
    return "%s %s %s" % (a or "?", arrow, b or "?")
