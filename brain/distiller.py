# -*- coding: utf-8 -*-
"""反馈蒸馏：用户反馈 → 候选 → 门禁 → 写入 SQLite。

与 learning.py 的学习闭环同构（复用 Candidate / LearningReport /
MemoryGate），额外提供一条可选的 LLM 提炼路径：把一句反馈压成一条可复用
的 rule / fact，再由 MemoryGate 决定能不能进 K。

硬约束：
- 证据只能是用户 feedback。模型自己的 answer 既不作证据、也不进提示词，
  否则等于拿「我说过的话」给「世界的样子」作证；若 LLM 产出的文本与
  answer 高度相似，视为把答案当证据，整条候选弃用并回退规则式。
- 任何写入前都必须过 MemoryGate.check；被拒时返回带原因的 LearningReport，
  不落库。
- LLM 只调用一次；返回不是合法 JSON、缺 text、kind 越界或 confidence
  非数，一律视为解析失败并回退规则式，不做“猜一半”的写入。
- 无 LLM 或解析失败时的规则式映射：correction → rule、preference → fact、
  failure → rule、其他 → fact。
"""
from __future__ import annotations

import json

from .learning import Candidate, Distiller, LearningReport, MemoryGate
from .memory import Memory
from .textutil import similarity

# 蒸馏文本与 answer 的相似度达到该值，即判定为“拿答案当证据”
_ANSWER_ECHO = 0.8


def _parse_llm(raw: str, answer: str) -> Candidate | None:
    """解析 LLM 输出；任何不合格都返回 None（触发规则式回退）。"""
    if not raw:
        return None
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    text = str(data.get("text") or "").strip()
    if not text:
        return None
    kind = str(data.get("kind") or "").strip().lower()
    if kind not in ("rule", "fact"):
        return None
    if data.get("confidence") is None:
        return None
    try:
        confidence = float(data["confidence"])
    except (TypeError, ValueError):
        return None
    if (answer or "").strip() and similarity(text, answer) >= _ANSWER_ECHO:
        return None
    scope = str(data.get("scope") or "").strip() or "general"
    return Candidate(text=text, kind=kind, scope=scope,
                     confidence=max(0.0, min(1.0, confidence)))


class FeedbackDistiller:
    """把反馈蒸馏成候选并写入记忆；写入必须经过 MemoryGate。"""

    def __init__(self, memory: Memory, llm=None):
        self.memory = memory
        self.llm = llm
        self.gate = MemoryGate()
        self.fallback = Distiller()

    def distill(self, task: str, answer: str, feedback: str,
                kind: str = "correction") -> LearningReport:
        """提炼一条反馈并尝试入库。

        kind 缺省为 correction；answer 仅保留在签名里与 LearningLoop 对齐，
        绝不作为证据。
        """
        evidence = (feedback or "").strip()
        candidate = None
        if self.llm is not None:
            candidate = self._from_llm(task, evidence, answer, kind)
        if candidate is None:
            candidate = self.fallback.from_feedback(
                task, answer, feedback, kind)
        candidate = self._with_evidence(candidate, evidence)
        ok, reason = self.gate.check(candidate, self.memory)
        if not ok:
            return LearningReport(False, reason, candidate=candidate,
                                  rejected=[reason])
        meta = {"scope": candidate.scope, "evidence": evidence,
                "status": "approved", "source": "distiller"}
        if candidate.kind == "rule":
            item_id = self.memory.remember_rule(
                candidate.text, source="distiller",
                confidence=candidate.confidence, meta=meta)
        else:
            item_id = self.memory.remember_fact(
                candidate.text, source="distiller",
                confidence=candidate.confidence, meta=meta)
        return LearningReport(True, "accepted", item_id, candidate)

    def _from_llm(self, task: str, evidence: str, answer: str,
                  kind: str) -> Candidate | None:
        """调用一次 LLM 提炼；异常或解析失败返回 None。"""
        prompt = (
            "把用户反馈提炼成一条可复用的知识，只输出一个 JSON 对象。\n"
            "任务：%s\n反馈类型：%s（correction / preference / failure）\n"
            "用户反馈：%s\n"
            "字段：text（一句话，陈述规则或事实）/ kind（rule|fact）/ "
            "scope（general|task|preference）/ confidence（0-1 的数）。\n"
            "correction、failure 一般 kind=rule；preference 一般 kind=fact。\n"
            "只依据用户反馈，不要复述任务的答案，不要编造反馈里没有的内容。\n"
            "只输出 JSON。" % (task, kind, evidence)
        )
        try:
            raw = self.llm.complete(prompt)
        except Exception:
            return None
        return _parse_llm(raw, answer)

    @staticmethod
    def _with_evidence(c: Candidate, evidence: str) -> Candidate:
        """统一收口：证据锁定为 feedback，来源锁定为 distiller。"""
        kind = c.kind if c.kind in ("rule", "fact") else "fact"
        try:
            confidence = float(c.confidence)
        except (TypeError, ValueError):
            confidence = 0.5
        scope = (c.scope or "").strip() or "general"
        return Candidate(text=(c.text or "").strip(), kind=kind,
                         scope=scope, evidence=evidence,
                         confidence=max(0.0, min(1.0, confidence)),
                         source="distiller")
