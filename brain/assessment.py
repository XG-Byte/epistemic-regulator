# -*- coding: utf-8 -*-
"""单方案结构化评估：法律 + 替代 + 道德披露 + 风险。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .morals import MoralImpact
from .rules import LegalAlternative, Rule, RuleEngine


@dataclass
class OptionAssessment:
    option: str
    legal_status: str = "unknown"   # clear|conditional|restricted
    rules: list[dict] = field(default_factory=list)
    alternatives: list[dict] = field(default_factory=list)
    moral: dict | None = None
    risks: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "option": self.option,
            "legal_status": self.legal_status,
            "rules": self.rules,
            "alternatives": self.alternatives,
            "moral": self.moral,
            "risks": self.risks,
        }


def assess_option(option: str, rules: list[Rule], context: dict,
                  moral: MoralImpact | None = None,
                  risks: list[str] | None = None) -> OptionAssessment:
    engine = RuleEngine()
    results = [engine.assess(r, context) for r in rules]
    if any(r.applies == "yes" for r in results):
        status = "restricted"
    elif any(r.applies == "ambiguous" for r in results):
        status = "conditional"
    else:
        status = "clear"
    alts = []
    seen = set()
    for a in results:
        for x in a.alternatives:
            key = (x.change, x.lawful, x.note)
            if key not in seen:
                seen.add(key)
                alts.append(x.to_dict())
    return OptionAssessment(
        option=option, legal_status=status,
        rules=[r.to_dict() for r in results],
        alternatives=alts,
        moral=moral.to_dict() if moral else None,
        risks=list(risks or []))
