# -*- coding: utf-8 -*-
"""噪声底：同一目标跑两遍，量 delta / base_outcome 的差。"""
from __future__ import annotations

import json
import os

from brain.core import ExternalBrain
from brain.llm import DeepSeekLLM, LLMAnswerer, LLMSolver
from constraint_extractor import ConstraintExtractor
from evoc_engine import Environment

TASK = "我现有资金1000元，三个月内存到3000元，应该怎么安排？"


def run_once(tag: str):
    db = "out/noise_%s.db" % tag
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(db + suffix)
        except OSError:
            pass
    llm = DeepSeekLLM()
    solver = LLMSolver(llm)
    brain = ExternalBrain(
        db, env=Environment(max_asks=1, lambda_h=0.4, max_samples=2),
        solver=solver, answerer=LLMAnswerer(solver),
        extractor=ConstraintExtractor(llm=llm, trigger="v2"),
        extract_samples=1)
    llm.set_meta(brain.meta)
    out = brain.think(TASK, task_id="noise-" + tag)
    traces = [t for t in brain.store.all_traces()
              if t["task_id"] == "noise-" + tag
              and t["kind"] in ("ask", "answer")]
    meta = {}
    if traces:
        raw = traces[-1].get("meta") or "{}"
        try:
            meta = json.loads(raw) if isinstance(raw, str) else raw
        except Exception:
            meta = {}
    brain.close()
    return out.kind, meta


def main():
    if not os.getenv("DEEPSEEK_API_KEY"):
        print("缺少 DEEPSEEK_API_KEY")
        return
    k1, m1 = run_once("a")
    k2, m2 = run_once("b")
    print("kind:", k1, k2)
    b1, b2 = m1.get("base_outcome"), m2.get("base_outcome")
    print("base_outcome:", b1, b2,
          "abs_diff:", None if b1 is None or b2 is None
          else abs(b1 - b2))
    d1 = {x["key"]: x["delta"] for x in m1.get("sensitivity", [])}
    d2 = {x["key"]: x["delta"] for x in m2.get("sensitivity", [])}
    keys = sorted(set(d1) & set(d2))
    diffs = []
    for k in keys:
        diffs.append((k, d1[k], d2[k], abs(d1[k] - d2[k])))
    for row in sorted(diffs, key=lambda x: -x[3]):
        print("%-16s %8.4f %8.4f  diff=%.4f" % row)
    print("max_delta_diff:", max((x[3] for x in diffs), default=None))


if __name__ == "__main__":
    main()
