# -*- coding: utf-8 -*-
"""用户公理提案的硬验证门。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .metacognition import MetaCognition, MetaRule
from .textutil import similarity

VAGUE = ["所有", "任何", "总是", "永远", "毫无例外", "一切"]
BOUNDARY = ["除", "除非", "当", "如果", "在", "边界", "适用范围",
            "不适用", "仅", "只"]
NEG = ["不得", "禁止", "不能", "不许", "不要", "不应"]
POS = ["必须", "应当", "应该", "要", "优先"]


@dataclass
class AxiomProposal:
    id: str
    statement: str
    domains: list[str] = field(default_factory=list)
    rationale: str = ""
    author: str = "user"
    killed_by_condition: str = ""


@dataclass
class VettingResult:
    verdict: str                  # rejected | needs_human | ready
    formalized: str = ""
    contradictions: list[str] = field(default_factory=list)
    counterexamples: list[str] = field(default_factory=list)
    impact: dict = field(default_factory=dict)
    reasons: list[str] = field(default_factory=list)


class AxiomVetter:
    def __init__(self, meta: MetaCognition, llm=None, impact_runner=None):
        self.meta = meta
        self.llm = llm
        self.impact_runner = impact_runner

    def formalize(self, p: AxiomProposal) -> tuple[str, list[str]]:
        text = (p.statement or "").strip()
        reasons = []
        if len(text) < 8:
            reasons.append("statement too short")
        if any(w in text for w in VAGUE) and not any(
                w in text for w in BOUNDARY):
            reasons.append("vague universal without boundary")
        return text, reasons

    def check_consistency(self, p: AxiomProposal,
                          formalized: str) -> list[str]:
        out = []
        for rule in self.meta.rules:
            if rule.status != "active" or rule.id == p.id:
                continue
            if similarity(formalized, rule.statement) < 0.4:
                continue
            a_neg = any(w in formalized for w in NEG)
            b_neg = any(w in rule.statement for w in NEG)
            a_pos = any(w in formalized for w in POS)
            b_pos = any(w in rule.statement for w in POS)
            if (a_neg and b_pos) or (a_pos and b_neg):
                out.append("contradicts %s: %s" % (rule.id, rule.statement))
        return out

    def find_counterexamples(self, p: AxiomProposal,
                             formalized: str) -> list[str]:
        if self.llm is None:
            return []
        prompt = (
            "你是对抗审查员。候选公理：%s\n现有公理：%s\n"
            "请列出 3 个该公理会导致错误/荒谬决策的反例场景。"
            "只输出 JSON 字符串数组。"
            % (formalized, "\n".join(
                "- " + r.statement for r in self.meta.axioms())))
        raw = self.llm.complete(prompt)
        start, end = raw.find("["), raw.rfind("]")
        if start < 0 or end < 0:
            return []
        try:
            data = json.loads(raw[start:end + 1])
            return [str(x) for x in data][:5]
        except Exception:
            return []

    def impact_check(self, p: AxiomProposal) -> dict:
        if self.impact_runner is None:
            return {"status": "skipped"}
        result = self.impact_runner(p) or {}
        result.setdefault("status", "ok")
        return result

    def review(self, p: AxiomProposal) -> VettingResult:
        formalized, reasons = self.formalize(p)
        if reasons:
            return VettingResult("rejected", formalized, reasons=reasons)

        contradictions = self.check_consistency(p, formalized)
        if contradictions:
            return VettingResult("rejected", formalized,
                                 contradictions=contradictions)

        counterexamples = self.find_counterexamples(p, formalized)
        if counterexamples:
            return VettingResult("needs_human", formalized,
                                 counterexamples=counterexamples,
                                 reasons=["counterexamples found"])

        impact = self.impact_check(p)
        if impact.get("status") == "skipped":
            return VettingResult("needs_human", formalized, impact=impact,
                                 reasons=["impact check not run"])
        if (float(impact.get("with", 0)) <
                float(impact.get("without", 0)) - 0.01):
            return VettingResult("rejected", formalized, impact=impact,
                                 reasons=["negative impact"])

        return VettingResult("ready", formalized, impact=impact)

    def commit(self, p: AxiomProposal, result: VettingResult,
               human: bool = False) -> tuple[bool, str]:
        if result.verdict != "ready":
            return False, "not ready: " + result.verdict
        if not human:
            return False, "human signature required"
        rule = MetaRule(
            id=p.id, statement=result.formalized, level="rule",
            scope=p.domains or ["general"],
            evidence=[p.rationale] if p.rationale else [],
            status="candidate",
            killed_by_condition=p.killed_by_condition)
        self.meta.add_candidate(rule)
        return True, "candidate"
