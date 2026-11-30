# -*- coding: utf-8 -*-
"""真实 LLM 的 scope/owner 分类探针。"""
from __future__ import annotations

import os
import sys

from brain.llm import DeepSeekLLM
from constraint_extractor import ConstraintExtractor, ConstraintPipeline

TASKS = [
    ("finance", "我月入1万，想3年内存钱，应该怎么安排？"),
    ("universal", "解释机会成本，并说明它在个人理财中的意义。"),
    ("fence", "用20米篱笆围一块矩形菜地，最大面积是多少？"),
]


def show(tag, items):
    for c in items:
        print("  [%s] owner=%s scope=%s kind=%s | %s"
              % (tag, c.owner, c.scope, c.kind, c.text[:70]))


def main():
    if not os.getenv("DEEPSEEK_API_KEY"):
        print("缺少 DEEPSEEK_API_KEY")
        return
    llm = DeepSeekLLM()
    for name, task in TASKS:
        print("=" * 70)
        print(name, task)
        ex = ConstraintExtractor(llm=llm)
        first = ex.extract(task)
        print("extract:", len(first))
        show("E", first)
        print("askable:", [c.text[:50] for c in
                           ConstraintPipeline.select_for_ask(first)])
        if name in ("finance", "fence"):
            missing = ex.find_missing(task, first)
            print("missing:", len(missing), ex.last_stats)
            show("M", missing[:10])
            print("askable all:", [c.text[:50] for c in
                                    ConstraintPipeline.select_for_ask(
                                        first + missing)])


if __name__ == "__main__":
    sys.exit(main())
