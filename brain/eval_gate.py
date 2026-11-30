# -*- coding: utf-8 -*-
"""评估门：新策略必须在留出任务上赢过旧策略。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .policy_store import PolicyStore


@dataclass
class GateResult:
    passed: bool
    old_score: float
    new_score: float
    old_cost: float
    new_cost: float
    reasons: list[str] = field(default_factory=list)


class EvalGate:
    def __init__(self, min_delta: float = 0.0,
                 max_cost_increase: float = 0.2):
        self.min_delta = min_delta
        self.max_cost_increase = max_cost_increase

    @staticmethod
    def _run(tasks, runner, policy: dict) -> tuple[float, float, int]:
        scores, costs, violations = [], [], 0
        for task in tasks:
            r = runner(task, policy) or {}
            scores.append(float(r.get("score", 0.0)))
            costs.append(float(r.get("cost", 0.0)))
            violations += 1 if r.get("scope_violation") else 0
        n = max(len(tasks), 1)
        return sum(scores) / n, sum(costs) / n, violations

    def compare(self, tasks, runner, old: dict, new: dict) -> GateResult:
        old_score, old_cost, old_v = self._run(tasks, runner, old)
        new_score, new_cost, new_v = self._run(tasks, runner, new)
        reasons = []
        if new_score < old_score + self.min_delta:
            reasons.append("score %.3f < old %.3f + %.3f" % (
                new_score, old_score, self.min_delta))
        if new_cost > old_cost * (1 + self.max_cost_increase) + 1e-9:
            reasons.append("cost %.3f > old %.3f × %.2f" % (
                new_cost, old_cost, 1 + self.max_cost_increase))
        if new_v:
            reasons.append("scope violations: %d" % new_v)
        if old_v:
            reasons.append("old policy had scope violations: %d" % old_v)
        return GateResult(not reasons, old_score, new_score,
                          old_cost, new_cost, reasons)

    def propose(self, policy_store: PolicyStore, key: str, candidate: dict,
                tasks, runner, reason: str = "") -> tuple[int, GateResult]:
        old = policy_store.active(key) or {}
        version = policy_store.put(key, candidate, "candidate", reason)
        result = self.compare(tasks, runner, old, candidate)
        if result.passed:
            policy_store.promote(key, version)
        return version, result
