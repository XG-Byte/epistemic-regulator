# -*- coding: utf-8 -*-
"""真实 DeepSeek 接入演示。

先设置环境变量（不要写进代码）：
    DEEPSEEK_API_KEY=sk-...
    DEEPSEEK_MODEL=deepseek-chat

运行：
    python -m brain.live_demo "用20米篱笆围一块矩形菜地，最大面积是多少？"
"""
from __future__ import annotations

import argparse
import os

from constraint_extractor import ConstraintExtractor
from evoc_engine import Environment

from .core import ExternalBrain
from .llm import DeepSeekLLM, LLMAnswerer, LLMSolver

FENCE = "用20米篱笆围一块矩形菜地，最大面积是多少？"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("task", nargs="?", default=FENCE)
    p.add_argument("--db", default="brain_live.db")
    p.add_argument("--lambda-h", type=float, default=0.4)
    p.add_argument("--samples", type=int, default=2)
    p.add_argument("--trigger", choices=["v1", "v2"], default="v2")
    args = p.parse_args()

    if not os.getenv("DEEPSEEK_API_KEY"):
        print("缺少 DEEPSEEK_API_KEY。请先在当前终端设置：")
        print('  $env:DEEPSEEK_API_KEY = "sk-..."')
        print('  $env:DEEPSEEK_MODEL = "deepseek-chat"')
        return

    llm = DeepSeekLLM()
    solver = LLMSolver(llm)
    brain = ExternalBrain(
        args.db,
        env=Environment(max_asks=1, lambda_h=args.lambda_h, max_samples=2),
        solver=solver,
        answerer=LLMAnswerer(solver),
        extractor=ConstraintExtractor(llm=llm, trigger=args.trigger),
        extract_samples=args.samples,
    )
    llm.set_meta(brain.meta)

    out = brain.think(args.task)
    print("\n[%s]" % out.kind)
    print(out.text)
    if out.roots:
        print("\n根约束：")
        for r in out.roots:
            print("  - " + r)
    if out.evidence:
        print("\n证据：")
        for e in out.evidence:
            print("  - " + e)
    print("\n成本（抽象单位）：%.3f" % out.cost)
    print("抽取统计：", brain.extractor.last_stats)
    brain.close()


if __name__ == "__main__":
    main()
