# -*- coding: utf-8 -*-
"""通用敏感度 producer：把 unknowns 变成 delta_u，并标记来源。"""
from __future__ import annotations

from dataclasses import dataclass, replace

from constraint_extractor import Constraint

from .applicability import applicable_slots
from .goal_frame import GoalFrame
from .sensitivity import (CounterfactualSensitivity, Unknown,
                          apply_to_constraints)
from .skeleton import parse_number


@dataclass
class ProducerReport:
    constraints: list[Constraint]
    measured: int = 0
    fallback: int = 0
    unmeasured: int = 0
    failed: int = 0
    skipped: int = 0
    deltas: dict | None = None
    base_outcome: float | None = None
    conclusion_scale: float = 1.0
    key_impacts: dict | None = None
    assumptions: dict | None = None


DEFAULT_ASSUMPTIONS = {
    "time": 20.0, "survival": 3000.0, "income": 3000.0,
    "skills": 0.5, "risk": 0.5, "legal": 1.0,
}


def _key(c: Constraint) -> str:
    return c.key or c.dimension or c.text


SLOT_WORDS = [
    ("baseline", ("基础", "起点", "现有水平", "当前水平", "经验")),
    ("target", ("目标", "达到", "标准", "期望", "交流水平")),
    ("resources", ("资源", "渠道", "人脉", "设备", "库存", "预算", "本金",
                   "资金")),
    ("income", ("工资", "收入", "月薪", "结余")),
    ("time", ("时间", "每天", "每周", "小时")),
    ("legal", ("法律", "法规", "许可", "合规", "监管", "牌照")),
    ("survival", ("生存", "生活开支", "必要支出", "负债", "应急")),
    ("skills", ("技能", "能力", "专长")),
    ("risk", ("风险", "亏损", "承受")),
]


def infer_slot(text: str) -> str:
    for key, words in SLOT_WORDS:
        if any(w in text for w in words):
            return key
    return ""


SLOT_TO_DIM = {"capital": "resources", "survival": "survival_cost",
               "legal": "environment_legal", "skills": "capability"}


def slot_allowed(key: str, slots: set[str]) -> bool:
    if key in slots:
        return True
    dim = SLOT_TO_DIM.get(key)
    if dim:
        return dim in slots
    return True


class GenericSensitivityProducer:
    """廉价骨架：不调 LLM，只按资本/时间/生存/技能/法律做算式。"""

    def __init__(self):
        self.engine = CounterfactualSensitivity()

    def produce(self, task: str, frame: GoalFrame | None,
                constraints: list[Constraint],
                resolved_values: dict | None = None) -> ProducerReport:
        resolved_values = dict(resolved_values or {})
        resolved = set(resolved_values)
        if frame is None or not frame.is_goal:
            out = [replace(c, delta_source="not_applicable")
                   for c in constraints]
            return ProducerReport(out, fallback=0)

        current = frame.current if frame.current is not None else 1000.0
        target = frame.target if frame.target is not None else current
        base = {
            "capital": current, "time": 20.0, "survival": 3000.0,
            "legal": 1.0, "skills": 0.5, "risk": 0.5, "income": 3000.0,
            "baseline": 0.5, "target": 0.5,
        }
        default_base = dict(base)
        for key, value in resolved_values.items():
            num = parse_number(value)
            if num is not None:
                base[key] = num
        conclusion_scale = max(abs(target), abs(current), 1.0)
        specs = {
            "capital": (0.0, max(current * 2, target * 0.2, 1000.0),
                        max(target, current, 1.0), "continuous"),
            "time": (0.0, 40.0, 40.0, "continuous"),
            "survival": (0.0, 5000.0, 5000.0, "continuous"),
            "income": (0.0, 10000.0, 10000.0, "continuous"),
            "legal": (0.0, 1.0, 1.0, "categorical"),
            "skills": (0.0, 1.0, 1.0, "categorical"),
            "risk": (0.0, 1.0, 1.0, "categorical"),
        }
        dim_to_key = {
            "resources": "capital", "time": "time",
            "survival_cost": "survival", "environment_legal": "legal",
            "capability": "skills", "risk": "risk",
        }
        unknown_keys = {}
        skipped = 0
        slots = applicable_slots(task, frame)
        assumed = {
            k: v for k, v in DEFAULT_ASSUMPTIONS.items()
            if k in base and k not in resolved and slot_allowed(k, slots)
        }
        for c in constraints:
            key = (dim_to_key.get(c.dimension) or dim_to_key.get(c.key)
                   or infer_slot(c.text) or _key(c))
            if not slot_allowed(key, slots):
                continue
            if key in resolved:
                continue
            if key not in unknown_keys:
                unknown_keys[key] = "continuous"
            if key in specs:
                unknown_keys[key] = specs[key][3]

        unknowns = []
        for name, kind in unknown_keys.items():
            if name not in specs:
                low, high, scale, kind = 0.0, 1.0, 1.0, kind
            else:
                low, high, scale, kind = specs[name]
            unknowns.append(Unknown(
                name=name, question="", low=low, high=high,
                base=base.get(name), scale=scale, kind=kind))

        def evaluator(a):
            if not a.get("legal", 1.0):
                return -1.0
            cap = float(a.get("capital", current))
            time_ = float(a.get("time", 20.0))
            survival = float(a.get("survival", 3000.0))
            skills = float(a.get("skills", 0.5))
            risk = float(a.get("risk", 0.5))
            income = float(a.get("income", 3000.0))
            baseline = float(a.get("baseline", 0.5))
            target_level = float(a.get("target", 0.5))
            profit = cap * (0.10 + 0.30 * skills) + time_ * 30.0 * (
                0.5 + skills + 0.3 * baseline) + income * 3.0
            net = profit - survival * 2.0
            gap = max(target - cap, 0.0)
            return net - gap * (0.5 + risk) * (1.5 - target_level)

        base_outcome = evaluator(base)
        key_impacts = {}
        for key in resolved_values:
            if key not in base:
                continue
            alt = dict(base)
            alt[key] = default_base.get(key, base[key])
            v = evaluator(alt)
            key_impacts[key] = abs(base_outcome - v) / max(
                abs(v), conclusion_scale, 1e-6)
        results = self.engine.analyze(unknowns, evaluator,
                                      interactions=False)
        mapped = []
        for c in constraints:
            nk = (dim_to_key.get(c.dimension) or dim_to_key.get(c.key)
                  or infer_slot(c.text))
            key = nk or _key(c)
            if not slot_allowed(key, slots):
                skipped += 1
                continue
            mapped.append(replace(c, key=nk) if nk else c)
        measured = apply_to_constraints(mapped, results)
        out = []
        m = f = u = failed = 0
        deltas = {}
        for c in measured:
            key = _key(c)
            if key in resolved:
                c = replace(c, delta_u=0.0, delta_source="measured")
                m += 1
                deltas[key] = 0.0
            elif c.delta_u is not None:
                c = replace(c, delta_source="measured")
                m += 1
                deltas[key] = c.delta_u
            else:
                c = replace(c, delta_source="failed", delta_u=None)
                failed += 1
            out.append(c)
        return ProducerReport(out, m, f, u, failed, skipped, deltas,
                              base_outcome, conclusion_scale, key_impacts,
                              assumed)
