# -*- coding: utf-8 -*-
"""廉价结论骨架：数字与方向，不跑完整答案。"""
from __future__ import annotations

import re
from dataclasses import dataclass


def parse_number(value) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value or "").replace(",", "")
    m = re.search(r"-?\d+(?:\.\d+)?", s)
    if not m:
        return None
    x = float(m.group(0))
    if "万" in s:
        x *= 10000
    if "%" in s:
        x /= 100
    return x


@dataclass
class Skeleton:
    required_capital: float = 0.0
    available_capital: float = 0.0
    survival_cost: float = 0.0
    expected_return: float = 0.0
    ruin_probability: float = 0.0
    time_required: float = 0.0
    time_available: float = 0.0
    legal_ok: bool = True


@dataclass
class SkeletonOutcome:
    value: float
    info_score: float          # 0-1，数字/方向的丰富度
    direction: str             # feasible|conditional|infeasible|unknown


class SkeletonEvaluator:
    """不调用 LLM；只做资本/时间/存活/风险的算式。"""

    def __init__(self, skeleton: Skeleton):
        self.s = skeleton

    def __call__(self, assignment: dict) -> float:
        s = self.s
        capital = float(assignment.get("capital", s.available_capital))
        time_ = float(assignment.get("time", s.time_available))
        legal = bool(assignment.get("legal", s.legal_ok))
        if not legal:
            return -1e9
        if capital < s.required_capital or time_ < s.time_required:
            return -1e6
        net = s.expected_return - s.survival_cost
        return net * (1.0 - max(0.0, min(1.0, s.ruin_probability)))

    def outcome(self, assignment: dict) -> SkeletonOutcome:
        value = self(assignment)
        if value <= -1e8:
            return SkeletonOutcome(value, 1.0, "infeasible")
        if value <= -1e5:
            return SkeletonOutcome(value, 1.0, "conditional")
        numeric_fields = sum(1 for x in (
            self.s.required_capital, self.s.expected_return,
            self.s.survival_cost, self.s.time_required) if x)
        info = numeric_fields / 4.0
        direction = "feasible" if value > 0 else "unknown"
        return SkeletonOutcome(value, info, direction)


def coarse_filter(options, capital: float, time_hours: float,
                  legal_ok: bool = True, keep: int = 3):
    """便宜粗筛：明显资本/时间不符或违法的先砍，宁可留三个。"""
    out = []
    for o in options:
        if getattr(o, "legal", "") == "illegal":
            continue
        req_cap = parse_number(getattr(o, "capital_required", "")) or 0
        req_time = parse_number(getattr(o, "time_per_week", "")) or 0
        if req_cap > capital * 1.5:
            continue
        if time_hours and req_time > time_hours * 1.5:
            continue
        out.append(o)
    return out[:keep]
