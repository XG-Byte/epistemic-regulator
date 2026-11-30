# -*- coding: utf-8 -*-
"""A/B：裸模型 vs 现有机制，同一道开放题。"""
from __future__ import annotations

import os

from brain.core import ExternalBrain
from brain.llm import DeepSeekLLM, LLMAnswerer, LLMSolver
from constraint_extractor import ConstraintExtractor
from evoc_engine import Environment

TASK = ("我现有资金1000元，两个月后将资金做到10000元，"
        "它能否给出解决方案呢，就是通过发散。")


def main():
    if not os.getenv("DEEPSEEK_API_KEY"):
        print("缺少 DEEPSEEK_API_KEY")
        return

    raw_llm = DeepSeekLLM()
    raw = raw_llm.complete(TASK)
    print("=" * 72)
    print("RAW")
    print("=" * 72)
    print(raw)

    llm = DeepSeekLLM()
    solver = LLMSolver(llm)
    brain = ExternalBrain(
        "out/finance_compare.db",
        env=Environment(max_asks=1, lambda_h=0.4, max_samples=2),
        solver=solver,
        answerer=LLMAnswerer(solver),
        extractor=ConstraintExtractor(llm=llm, trigger="v2"),
        extract_samples=2,
    )
    llm.set_meta(brain.meta)
    out = brain.think(TASK, task_id="finance-compare")
    print("=" * 72)
    print("MECHANISM", out.kind)
    print("=" * 72)
    print(out.text)
    print("roots:", out.roots)
    print("choices:", out.choices)
    print("cost:", out.cost)
    brain.close()


if __name__ == "__main__":
    main()
