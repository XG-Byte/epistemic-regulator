# -*- coding: utf-8 -*-
"""校准：受控答案矩阵，比较 delta 预测与实际 impact。"""
from __future__ import annotations

from brain.applicability import applicable_slots
from brain.goal_frame import parse_goal
from brain.sensitivity_producer import GenericSensitivityProducer
from constraint_extractor import Constraint

TASK = "我现有资金1000元，三个月内存到3000元，应该怎么安排？"

SLOT_META = {
    "resources": ("capital", "本金"),
    "time": ("time", "可投入时间"),
    "survival_cost": ("survival", "生存成本"),
    "environment_legal": ("legal", "法律限制"),
    "capability": ("skills", "技能"),
    "risk": ("risk", "风险承受"),
    "income": ("income", "收入"),
    "baseline": ("baseline", "起点"),
    "target": ("target", "目标"),
}


def constraints_for(task, frame):
    out = []
    for slot in applicable_slots(task, frame):
        if slot not in SLOT_META:
            continue
        key, text = SLOT_META[slot]
        out.append(Constraint(text, 0.8, 0.8, 0.9, dimension=slot,
                              key=key, kind="parameter"))
    return out


def values_for(key, frame):
    current = frame.current or 1000
    target = frame.target or current
    if key == "capital":
        return [0, current / 2, current * 2]
    if key == "time":
        return [0, 20, 40]
    if key == "survival":
        return [0, 3000, 5000]
    if key == "income":
        return [0, 3000, 8000]
    if key in ("risk", "legal", "skills", "baseline", "target"):
        return [0, 0.5, 1]
    return [0, target / 2, target]


def main():
    frame = parse_goal(TASK)
    cs = constraints_for(TASK, frame)
    p = GenericSensitivityProducer()
    base = p.produce(TASK, frame, cs)
    print("base:", base.base_outcome, "scale:", base.conclusion_scale)
    print("%-10s %10s %10s %10s" % ("key", "delta", "actual", "ratio"))
    rows = []
    for key, pred in (base.deltas or {}).items():
        actual = 0.0
        for v in values_for(key, frame):
            r = p.produce(TASK, frame, cs,
                          resolved_values={key: str(v)})
            actual = max(actual, (r.key_impacts or {}).get(key, 0.0))
        rows.append((key, pred, actual))
    for key, pred, actual in sorted(rows, key=lambda x: -x[1]):
        ratio = actual / pred if pred else 0.0
        print("%-10s %10.4f %10.4f %10.2f" % (key, pred, actual, ratio))


if __name__ == "__main__":
    main()
