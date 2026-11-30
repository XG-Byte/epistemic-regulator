# -*- coding: utf-8 -*-
"""元认知层：公理、不变量、版本化升级/归档/回滚。"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .store import Store

LEVELS = ["observation", "heuristic", "rule", "invariant", "axiom"]

_DB_LEVEL = {
    "axiom": "axiom", "invariant": "invariant",
    "rule": "operator", "heuristic": "operator",
    "observation": "operator", "operator": "operator",
    "revision": "revision",
}
_FROM_DB = {
    "axiom": "axiom", "invariant": "invariant",
    "operator": "rule", "revision": "revision",
}


@dataclass
class MetaRule:
    id: str
    statement: str
    level: str = "heuristic"
    scope: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    check: str | None = None
    value_laden: bool = False
    status: str = "candidate"
    killed_by_condition: str = ""


DEFAULT_RULES = [
    MetaRule("truth_not_coherence", "自洽是过滤器，不是选择器。",
             "axiom", ["knowledge", "decision"], ["approved"],
             status="active",
             killed_by_condition="出现可验证的绝对真理且无需选择器"),
    MetaRule("three_questions",
             "决策必须区分：讲得通吗、允许吗、是真的吗。",
             "axiom", ["decision"], ["approved"], status="active",
             killed_by_condition="三者被证明不可分离"),
    MetaRule("provenance", "没有来源与原文，知识不能进入 approved。",
             "invariant", ["knowledge"], ["approved"],
             check="source and quote required", status="active",
             killed_by_condition="来源不可追溯但结果可独立复现"),
    MetaRule("model_replaceable", "换模型只换权重层，机制与记忆保留。",
             "axiom", ["architecture"], ["approved"], status="active",
             killed_by_condition="机制无法脱离模型独立存在"),
    MetaRule("attention_has_price", "算力与注意力都有价格。",
             "rule", ["decision", "cost"], ["approved"], status="active",
             killed_by_condition="注意力被证明无限且免费"),
    MetaRule("scope_required",
             "无授权、无 scope、无人类批准，不得发起主动测试。",
             "invariant", ["security", "lab"], ["approved"],
             check="scope gate required", status="active",
             killed_by_condition="法律或平台规则改变"),
]


class MetaCognition:
    def __init__(self, store: Store | None = None,
                 rules: list[MetaRule] | None = None):
        self.store = store
        if store is not None:
            rows = store.active_meta_rules()
            if rows:
                self.rules = [self._from_row(r) for r in rows]
                known = {r.id for r in self.rules}
                for d in DEFAULT_RULES:
                    if d.id not in known:
                        self.rules.append(d)
                        self._persist(d, "active")
            else:
                self.rules = list(DEFAULT_RULES)
                for r in self.rules:
                    self._persist(r, "active")
        else:
            self.rules = list(rules) if rules is not None else list(DEFAULT_RULES)

    def _from_row(self, row: dict) -> MetaRule:
        try:
            scope = json.loads(row.get("scope") or "[]")
        except Exception:
            scope = []
        try:
            evidence = json.loads(row.get("evidence") or "[]")
        except Exception:
            evidence = []
        return MetaRule(
            id=row["id"],
            statement=row["content"],
            level=_FROM_DB.get(row["level"], "rule"),
            scope=scope,
            evidence=evidence,
            check=row.get("check_spec") or None,
            status=row.get("status", "active"),
            killed_by_condition=row.get("killed_by_condition") or "",
        )

    def _persist(self, rule: MetaRule, status: str) -> None:
        if self.store is None:
            return
        self.store.append_meta_rule(
            rule.id, _DB_LEVEL.get(rule.level, "operator"),
            rule.statement, status, rule.killed_by_condition,
            check_spec=rule.check, scope=rule.scope, evidence=rule.evidence)

    def get(self, rule_id: str) -> MetaRule | None:
        return next((r for r in self.rules if r.id == rule_id), None)

    def add_candidate(self, rule: MetaRule) -> None:
        self.rules.append(rule)
        self._persist(rule, "candidate")

    def axioms(self) -> list[MetaRule]:
        return [r for r in self.rules
                if r.level == "axiom" and r.status == "active"]

    def invariants(self) -> list[MetaRule]:
        return [r for r in self.rules
                if r.level == "invariant" and r.status == "active"]

    def system_prompt(self) -> str:
        lines = []
        axioms = self.axioms()
        if axioms:
            lines.append("【系统公理】")
            lines += ["- " + r.statement for r in axioms]
        invariants = self.invariants()
        if invariants:
            lines.append("【系统不变量】")
            lines += ["- " + r.statement for r in invariants]
        return "\n".join(lines)

    def check_approval(self, item: dict) -> tuple[bool, str]:
        if not item.get("source") or not item.get("quote"):
            return False, "缺少来源/原文"
        if item.get("stakes") == "high" or item.get("value_laden"):
            return False, "高风险/价值判断需人类批准"
        return True, "ok"

    def promotion_eligible(self, rule: MetaRule) -> tuple[bool, list[str]]:
        reasons = []
        if not rule.check:
            reasons.append("缺少可执行检查")
        if len(set(rule.scope)) < 2:
            reasons.append("未跨至少两个范围")
        if len(rule.evidence) < 2:
            reasons.append("证据不足")
        if rule.value_laden:
            reasons.append("价值负载，需人类批准")
        return not reasons, reasons

    def promote(self, rule: MetaRule | str,
                human: bool = False) -> tuple[str, str]:
        if isinstance(rule, str):
            found = self.get(rule)
            if found is None:
                return "", "rule not found"
            rule = found
        idx = LEVELS.index(rule.level)
        if idx >= len(LEVELS) - 1:
            return rule.level, "已是最高级"
        target = LEVELS[idx + 1]
        if target in ("invariant", "axiom"):
            ok, reasons = self.promotion_eligible(rule)
            if not ok:
                return rule.level, "; ".join(reasons)
        if target == "axiom" and not human:
            return rule.level, "axiom 需要人类批准"
        rule.level = target
        rule.status = "active"
        self._persist(rule, "active")
        return target, "ok"

    def archive(self, rule_id: str, reason: str = "") -> bool:
        rule = self.get(rule_id)
        if rule is None:
            return False
        rule.status = "archived"
        self._persist(rule, "archived")
        return True

    def rollback(self, rule_id: str, version: int) -> bool:
        if self.store is None:
            return False
        row = self.store.meta_rule_at(rule_id, version)
        if row is None:
            return False
        level = _FROM_DB.get(row["level"], "rule")
        rule = self.get(rule_id)
        if rule is None:
            rule = MetaRule(rule_id, row["content"], level)
            self.rules.append(rule)
        rule.statement = row["content"]
        rule.level = level
        rule.status = "active"
        rule.killed_by_condition = row.get("killed_by_condition") or ""
        self._persist(rule, "active")
        return True

    def versions(self, rule_id: str) -> list[dict]:
        return self.store.meta_versions(rule_id) if self.store else []

    def demote(self, rule: MetaRule) -> str:
        idx = LEVELS.index(rule.level)
        if idx == 0:
            return rule.level
        rule.level = LEVELS[idx - 1]
        rule.status = "candidate"
        self._persist(rule, "active")
        return rule.level
