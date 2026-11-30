# -*- coding: utf-8 -*-
"""反事实敏感度：改变哪个未知量会让结论翻转。"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

EPS = 1e-6


@dataclass
class Unknown:
    name: str
    question: str
    low: float
    high: float
    base: float | None = None
    scale: float = 1.0
    kind: str = "continuous"   # continuous | categorical


@dataclass
class Sensitivity:
    name: str
    base_outcome: float
    low_outcome: float
    high_outcome: float
    delta: float               # 相对变化
    flips: bool
    kind: str = "variable"     # variable | interaction
    absolute_delta: float = 0.0


@dataclass
class AskDecision:
    question: Sensitivity | None
    reason: str                # sensitive | stop | skeleton_low_info


class CounterfactualSensitivity:
    def __init__(self, flip_threshold: float = 0.2,
                 ask_threshold: float = 0.15,
                 info_threshold: float = 0.5):
        self.flip_threshold = flip_threshold
        self.ask_threshold = ask_threshold
        self.info_threshold = info_threshold

    def _run(self, evaluator, assignment: dict) -> float:
        try:
            return float(evaluator(assignment))
        except Exception:
            return float("nan")

    @staticmethod
    def _rel(base: float, other: float, scale: float) -> float:
        if math.isnan(base) or math.isnan(other):
            return 0.0
        return abs(other - base) / max(abs(base), abs(scale), EPS)

    def _flip(self, base: float, other: float, scale: float) -> bool:
        if math.isnan(base) or math.isnan(other):
            return False
        if (base >= 0) != (other >= 0):
            return True
        return self._rel(base, other, scale) > self.flip_threshold

    def analyze(self, unknowns: list[Unknown], evaluator,
                interactions: bool = True) -> list[Sensitivity]:
        base_assign = {
            u.name: (u.base if u.base is not None else (u.low + u.high) / 2)
            for u in unknowns
        }
        scales = {u.name: u.scale for u in unknowns}
        base = self._run(evaluator, base_assign)
        results: list[Sensitivity] = []

        for u in unknowns:
            low_assign = dict(base_assign)
            high_assign = dict(base_assign)
            low_assign[u.name] = u.low
            high_assign[u.name] = u.high
            lo = self._run(evaluator, low_assign)
            hi = self._run(evaluator, high_assign)
            flips = (self._flip(base, lo, u.scale)
                     or self._flip(base, hi, u.scale))
            if u.kind == "categorical":
                delta = 1.0 if flips else 0.0
            else:
                delta = max(self._rel(base, lo, u.scale),
                            self._rel(base, hi, u.scale))
            abs_delta = max(
                0.0 if math.isnan(lo) else abs(lo - base),
                0.0 if math.isnan(hi) else abs(hi - base))
            results.append(Sensitivity(
                u.name, base, lo, hi, delta, flips,
                absolute_delta=abs_delta))

        if interactions:
            for i in range(len(unknowns)):
                for j in range(i + 1, len(unknowns)):
                    a, b = unknowns[i], unknowns[j]
                    low_assign = dict(base_assign)
                    high_assign = dict(base_assign)
                    low_assign[a.name] = a.low
                    low_assign[b.name] = b.low
                    high_assign[a.name] = a.high
                    high_assign[b.name] = b.high
                    lo = self._run(evaluator, low_assign)
                    hi = self._run(evaluator, high_assign)
                    scale = max(a.scale, b.scale)
                    joint = max(self._rel(base, lo, scale),
                                self._rel(base, hi, scale))
                    individual = max(
                        next(r.delta for r in results if r.name == a.name),
                        next(r.delta for r in results if r.name == b.name))
                    if joint > individual + 1e-9:
                        results.append(Sensitivity(
                            a.name + "×" + b.name, base, lo, hi, joint,
                            self._flip(base, lo, scale)
                            or self._flip(base, hi, scale),
                            kind="interaction",
                            absolute_delta=max(abs(lo - base),
                                               abs(hi - base))))

        results.sort(key=lambda r: -r.delta)
        return results

    def decide(self, results: list[Sensitivity],
               skeleton_info: float = 1.0) -> AskDecision:
        if not results:
            return AskDecision(None, "stop")
        top = max(results, key=lambda r: r.delta)
        if top.delta >= self.ask_threshold:
            return AskDecision(top, "sensitive")
        if skeleton_info < self.info_threshold:
            return AskDecision(top, "skeleton_low_info")
        return AskDecision(None, "stop")

    def next_question(self, results: list[Sensitivity],
                      skeleton_info: float = 1.0) -> Sensitivity | None:
        return self.decide(results, skeleton_info).question

    def assumptions(self, results: list[Sensitivity]) -> list[str]:
        return [r.name for r in results
                if r.kind == "variable" and r.delta < self.ask_threshold]


def apply_to_constraints(constraints, results: list[Sensitivity]):
    """把测得的 delta 写进 Constraint.delta_u；EVOC 只读这一个字段。"""
    deltas = {r.name: r.delta for r in results if r.kind == "variable"}
    out = []
    for c in constraints:
        key = c.key or c.dimension or c.text
        if key in deltas:
            c = replace(c, delta_u=deltas[key])
        out.append(c)
    return out
