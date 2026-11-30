# -*- coding: utf-8 -*-
"""调试 Self-Consistency：对指定任务抽 num_samples 次并打印合并结果。"""
import sys

from brain.llm import DeepSeekLLM
from constraint_extractor import ConstraintExtractor


def main():
    task = sys.argv[1] if len(sys.argv) > 1 else "你好"
    ex = ConstraintExtractor(llm=DeepSeekLLM())
    cs = ex.extract(task, num_samples=2)
    print("task:", task)
    print("stats:", ex.last_stats)
    for c in cs:
        print("  [%s] %s  i=%.2f u=%.2f score=%.3f"
              % (c.cluster, c.text, c.impact, c.uncertainty, c.score))


if __name__ == "__main__":
    main()
