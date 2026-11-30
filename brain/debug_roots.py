# -*- coding: utf-8 -*-
"""调试：v2 抽取 + 找漏 + 过滤，打印候选与根。"""
from brain.llm import DeepSeekLLM
from constraint_extractor import ConstraintExtractor

TASK = "用20米篱笆围一块矩形菜地，最大面积是多少？"


def main():
    ex = ConstraintExtractor(llm=DeepSeekLLM(), trigger="v2")
    first = ex.extract(TASK, num_samples=2)
    missing = ex.find_missing(TASK, first)
    allc = first + missing
    print("stats:", ex.last_stats, "first:", len(first), "missing:", len(missing))

    print("--- candidates (after bias) ---")
    for c in allc:
        b = ex.apply_default_bias(c)
        keep = b.score >= ex.tau and b.impact >= ex.min_impact
        print("  %s [%s] %s  i=%.2f u=%.2f s=%.3f q=%s src=%s"
              % ("KEEP" if keep else "drop", c.cluster, c.text[:45],
                 b.impact, b.uncertainty, b.score,
                 ex._is_question(c.text), c.source))

    roots = ex.filter_and_cluster(allc)
    print("--- roots ---")
    for c in roots:
        print("  [%s] %s  s=%.3f q=%s"
              % (c.cluster, c.text, c.score, ex._is_question(c.text)))


if __name__ == "__main__":
    main()
