# -*- coding: utf-8 -*-
"""规则适用性与合法替代：条件生效，不是永久禁令。"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class LegalAlternative:
    change: str
    lawful: bool
    note: str = ""

    def to_dict(self) -> dict:
        return {"change": self.change, "lawful": self.lawful,
                "note": self.note}


@dataclass
class Rule:
    id: str
    condition: dict = field(default_factory=dict)
    obligation: str = ""
    exception: list[str] = field(default_factory=list)
    jurisdiction: str = ""
    version: str = ""
    as_of: str = ""
    penalty: str = ""
    enforcement: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id, "condition": self.condition,
            "obligation": self.obligation, "exception": self.exception,
            "jurisdiction": self.jurisdiction, "version": self.version,
            "as_of": self.as_of, "penalty": self.penalty,
            "enforcement": self.enforcement,
        }


@dataclass
class RuleAssessment:
    rule_id: str
    applies: str          # yes | no | ambiguous
    obligations: list[str] = field(default_factory=list)
    alternatives: list[LegalAlternative] = field(default_factory=list)
    note: str = ""

    def to_dict(self) -> dict:
        return {"rule_id": self.rule_id, "applies": self.applies,
                "obligations": self.obligations,
                "alternatives": [a.to_dict() for a in self.alternatives],
                "note": self.note}


class RuleEngine:
    """规则匹配只做适用性判断；不代替律师。"""

    def _match(self, actual, expected) -> bool:
        if isinstance(expected, (list, tuple, set)):
            return any(self._match(actual, x) for x in expected)
        if actual is None:
            return False
        return str(expected) in str(actual) or str(actual) == str(expected)

    def applies(self, rule: Rule, context: dict) -> str:
        exc = context.get("exceptions") or []
        if any(e in rule.exception for e in exc):
            return "no"
        if any(e in context.get("flags", []) for e in rule.exception):
            return "no"
        ambiguous = False
        for key, expected in rule.condition.items():
            actual = context.get(key)
            if actual is None:
                ambiguous = True
                continue
            if not self._match(actual, expected):
                return "no"
        return "ambiguous" if ambiguous else "yes"

    def alternatives(self, rule: Rule, context: dict) -> list[LegalAlternative]:
        out = []
        c = rule.condition
        if "jurisdiction" in c:
            out.append(LegalAlternative(
                "change_jurisdiction", True,
                "换到规则不适用的辖区；需核实实际经营地与纳税地"))
        if "entity" in c:
            out.append(LegalAlternative(
                "change_entity", True,
                "换主体结构（个人/公司/合伙）；需核实实质经营"))
        if "license" in c:
            out.append(LegalAlternative(
                "obtain_license", True,
                "取得所需许可/资质后从事"))
        if "size" in c:
            out.append(LegalAlternative(
                "change_scale", True,
                "缩小规模到门槛以下；不得拆分规避"))
        if "activity" in c:
            out.append(LegalAlternative(
                "change_activity", True,
                "改为不被该条件覆盖的活动"))
        return out

    def assess(self, rule: Rule, context: dict) -> RuleAssessment:
        status = self.applies(rule, context)
        alts = self.alternatives(rule, context) if status != "no" else []
        note = ("规则条件不成立" if status == "no" else
                "需补充条件才能判断" if status == "ambiguous" else
                "规则适用，需履行义务或选择合法替代")
        return RuleAssessment(
            rule.id, status,
            [rule.obligation] if status == "yes" and rule.obligation else [],
            alts, note)

    def assess_all(self, rules: list[Rule],
                   context: dict) -> list[RuleAssessment]:
        return [self.assess(r, context) for r in rules]
