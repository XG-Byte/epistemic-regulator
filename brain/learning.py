# -*- coding: utf-8 -*-
"""学习闭环：反馈 → 蒸馏 → 门禁 → 写入 K。"""
from __future__ import annotations

from dataclasses import dataclass, field

from .memory import Memory, similarity


@dataclass
class Candidate:
    text: str
    kind: str = "fact"          # fact | rule
    scope: str = "general"
    evidence: str = ""
    confidence: float = 0.5
    source: str = "feedback"


@dataclass
class LearningReport:
    accepted: bool
    reason: str = ""
    item_id: str = ""
    candidate: Candidate | None = None
    rejected: list[str] = field(default_factory=list)


class Distiller:
    """只从明确反馈中提炼候选；不把模型自己的答案当证据。"""

    def from_feedback(self, task: str, answer: str, feedback: str,
                      kind: str = "correction") -> Candidate:
        text = (feedback or "").strip()
        if kind == "correction":
            return Candidate(text, "rule", "task", feedback,
                             0.8, "user_correction")
        if kind == "preference":
            return Candidate("用户偏好：" + text, "fact", "preference",
                             feedback, 0.8, "user_preference")
        if kind == "failure":
            return Candidate("失败模式：" + text, "rule", "task",
                             feedback, 0.7, "outcome_failure")
        return Candidate(text, "fact", "task", feedback, 0.6, "feedback")


class MemoryGate:
    def __init__(self, min_confidence: float = 0.6,
                 duplicate_threshold: float = 0.8):
        self.min_confidence = min_confidence
        self.dup = duplicate_threshold

    def check(self, c: Candidate, memory: Memory) -> tuple[bool, str]:
        if not c.evidence:
            return False, "no_evidence"
        if not c.text:
            return False, "empty"
        if c.confidence < self.min_confidence:
            return False, "low_confidence"
        pool = memory.store.all_facts() + memory.store.all_rules()
        if any(similarity(c.text, x["text"]) >= self.dup for x in pool):
            return False, "duplicate"
        return True, "ok"


class LearningLoop:
    def __init__(self, memory: Memory):
        self.memory = memory
        self.distiller = Distiller()
        self.gate = MemoryGate()

    def learn(self, task: str, answer: str, feedback: str,
              kind: str = "correction") -> LearningReport:
        c = self.distiller.from_feedback(task, answer, feedback, kind)
        ok, reason = self.gate.check(c, self.memory)
        if not ok:
            return LearningReport(False, reason, candidate=c,
                                  rejected=[reason])
        meta = {"scope": c.scope, "evidence": c.evidence,
                "status": "approved", "source": c.source}
        if c.kind == "rule":
            item_id = self.memory.remember_rule(
                c.text, source=c.source, confidence=c.confidence, meta=meta)
        else:
            item_id = self.memory.remember_fact(
                c.text, source=c.source, confidence=c.confidence, meta=meta)
        return LearningReport(True, "accepted", item_id, c)
