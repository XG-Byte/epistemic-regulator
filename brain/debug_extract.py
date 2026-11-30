# -*- coding: utf-8 -*-
"""调试：抽取、找漏、过滤全过程。"""
from brain.llm import DeepSeekLLM
from constraint_extractor import ConstraintExtractor, MISSING_PROMPT

TASK = "用20米篱笆围一块矩形菜地，最大面积是多少？"


def main():
    llm = DeepSeekLLM()
    ex = ConstraintExtractor(llm=llm)
    first = ex.extract(TASK)
    print("--- extract ---")
    for c in first:
        print("  [%s] %s  i=%.2f u=%.2f score=%.3f root=%s"
              % (c.cluster, c.text, c.impact, c.uncertainty, c.score, c.is_root))

    missing = ex.find_missing(TASK, first)
    print("--- missing ---")
    for c in missing:
        print("  [%s] %s  i=%.2f u=%.2f score=%.3f root=%s"
              % (c.cluster, c.text, c.impact, c.uncertainty, c.score, c.is_root))
    raw = llm.complete(MISSING_PROMPT.format(
        task=TASK,
        existing="\n".join("- " + c.text for c in first),
    ))
    print("--- missing raw (first 1200) ---")
    print(raw[:1200])

    roots = ex.filter_and_cluster(first + missing)
    print("--- roots ---")
    for c in roots:
        print("  [%s] %s  u=%.2f score=%.3f"
              % (c.cluster, c.text, c.uncertainty, c.score))


if __name__ == "__main__":
    main()
