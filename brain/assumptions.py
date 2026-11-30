# -*- coding: utf-8 -*-
"""高影响假设的显式声明与机器审计。"""
from __future__ import annotations

from constraint_extractor import Constraint, ConstraintPipeline


def high_impact_assumptions(roots: list[Constraint]) -> list[Constraint]:
    return [c for c in roots
            if c.scope == "environment"
            and not ConstraintPipeline.is_askable(c)
            and c.impact >= 0.5]


def audit_answer(answer: str, assumptions: list[Constraint]) -> list[str]:
    """答案里必须能定位到高影响假设的 key；否则视为 undeclared。"""
    text = answer or ""
    missing = []
    for c in assumptions:
        key = c.key or ""
        if key and key not in text:
            missing.append(c.text)
    return missing
