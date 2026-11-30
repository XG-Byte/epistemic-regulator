# -*- coding: utf-8 -*-
"""真实目标的多轮敏感度验收跑。"""
from __future__ import annotations

import os
import sys
from collections import Counter

from brain.core import ExternalBrain
from brain.llm import DeepSeekLLM, LLMAnswerer, LLMSolver
from constraint_extractor import ConstraintExtractor
from evoc_engine import Environment

TASK = (sys.argv[1] if len(sys.argv) > 1
        else "我现有资金1000元，两个月后将资金做到10000元，应该怎么安排？")
TID = sys.argv[2] if len(sys.argv) > 2 else "real-sens-finance"

ANSWER = {
    "capital": "1000", "resources": "1000", "time": "20",
    "survival": "3000", "survival_cost": "3000",
    "legal": "1", "environment_legal": "1",
    "skills": "1", "capability": "1", "risk": "0.5",
}


def main():
    if not os.getenv("DEEPSEEK_API_KEY"):
        print("缺少 DEEPSEEK_API_KEY")
        return
    for name in ("out/real_sens.db", "out/real_sens.db-wal",
                 "out/real_sens.db-shm"):
        try:
            os.remove(name)
        except OSError:
            pass
    llm = DeepSeekLLM()
    solver = LLMSolver(llm)
    brain = ExternalBrain(
        "out/real_sens.db",
        env=Environment(max_asks=1, lambda_h=0.4, max_samples=2),
        solver=solver, answerer=LLMAnswerer(solver),
        extractor=ConstraintExtractor(llm=llm, trigger="v2"),
        extract_samples=1,
    )
    llm.set_meta(brain.meta)

    for r in range(1, 5):
        out = brain.think(TASK, task_id=TID)
        print("=" * 70)
        print("ROUND", r, "KIND", out.kind)
        print(out.text[:800])
        traces = [t for t in brain.store.all_traces()
                  if t["task_id"] == TID and t["kind"] in ("ask", "answer")]
        if traces:
            meta = traces[-1].get("meta") or {}
            if isinstance(meta, str):
                try:
                    import json
                    meta = json.loads(meta)
                except Exception:
                    meta = {}
            print("sources:",
                  Counter(x.get("source") for x in
                          meta.get("sensitivity", [])))
            print("measured/fallback/unmeasured/failed:",
                  meta.get("measured"), meta.get("fallback"),
                  len(meta.get("unmeasured") or []), meta.get("failed"))
            print("no_gain:", meta.get("no_gain"),
                  "answer_impact:", meta.get("answer_impact"),
                  "from:", meta.get("answer_impact_from"))
            print("active/resolved:", meta.get("active_total"),
                  meta.get("resolved_total"),
                  "scale:", meta.get("conclusion_scale"))
            if meta.get("reframe"):
                print("reframe:", meta["reframe"].get("alternatives"),
                      "no_alt:", meta.get("reframe_no_alternative"))
            print("ask_evoc:", meta.get("ask_evoc"),
                  "round_cap_hit:", meta.get("round_cap_hit"))
            print("resolved:", meta.get("resolved"))
        rows = brain.store.task_unknowns(TID)
        asked = [x["unknown_key"] for x in rows if x["source"] == "asked"]
        print("asked keys:", asked)
        if out.kind != "ask":
            break
        for key in asked:
            val = ANSWER.get(key)
            if val is None and ("资源" in key or "技能" in key):
                val = "1"
            if val is None:
                val = "1"
            if val is not None:
                brain.store.set_task_unknown(TID, key, val, "user",
                                             brain.store.task_round(TID))
    print("=" * 70)
    print("total rounds:", brain.store.task_round(TID))
    print("unknown rows:", brain.store.task_unknowns(TID))
    brain.close()


if __name__ == "__main__":
    main()
