# -*- coding: utf-8 -*-
"""双库统一检索：DualStoreRetriever。

一次 retrieve() 同时问两个物理隔离的库，返回：
  * hits      —— 命中的条目（带来源标记 knowledge / memory）
  * coverage  —— CoverageResult(knowledge_hit, memory_hit, gap)

调用方不再拿一个 float 去猜「到底缺什么」。EVOC 只看三个判据：
is_empty → 问人；is_partial → 允许深挖；is_complete → 直接作答。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .coverage import CoverageResult, GapKind, compute_coverage
from .dualstore import KnowledgeDoc, KnowledgeStore, MemoryRecord, MemoryStore
from .textutil import bigrams, similarity

logger = logging.getLogger("brain.retrieval")

KNOWLEDGE = "knowledge"
MEMORY = "memory"


@dataclass(frozen=True)
class Need:
    """一个待回答的未知项（Task_unknowns 的一条）。"""
    key: str
    label: str = ""

    def __post_init__(self) -> None:
        if not str(self.key).strip():
            raise ValueError("Need.key 不能为空")

    @property
    def text(self) -> str:
        return self.label or self.key

    @classmethod
    def from_constraints(cls, constraints: Iterable) -> list["Need"]:
        """把约束/未知项直接转成 needs（key 优先，退化到维度/文本）。"""
        out: list[Need] = []
        seen: set[str] = set()
        for c in constraints:
            key = (getattr(c, "key", "") or getattr(c, "dimension", "")
                   or getattr(c, "text", ""))
            key = str(key).strip()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(cls(key=key, label=str(getattr(c, "text", "") or key)))
        return out


@dataclass(frozen=True)
class Hit:
    store: str                 # knowledge | memory
    item: object               # KnowledgeDoc | MemoryRecord
    score: float
    needs: tuple[str, ...] = ()   # 它回答了哪些未知项

    @property
    def text(self) -> str:
        return getattr(self.item, "text", "") or getattr(self.item, "content", "")

    @property
    def source(self) -> str:
        return (getattr(self.item, "doc_id", "")
                or getattr(self.item, "source", ""))

    @property
    def kind(self) -> str:
        return getattr(self.item, "kind", "doc")

    def as_evidence(self) -> dict:
        item = self.item
        ref = (getattr(item, "ref", "")
               or getattr(item, "doc_id", "")
               or getattr(item, "key", ""))
        return {"id": str(getattr(item, "doc_id", "")
                          or getattr(item, "key", "")),
                "ref": str(ref),
                "text": self.text,
                "source": self.source,
                "kind": self.kind,
                "store": self.store,
                "score": round(self.score, 4)}


@dataclass(frozen=True)
class RetrievalBundle:
    hits: tuple[Hit, ...] = ()
    coverage: CoverageResult = CoverageResult()
    needs: tuple[Need, ...] = ()
    provisioned: bool = False     # 两个库里是否有任何数据
    diagnostics: dict = field(default_factory=dict)

    @property
    def candidate_but_filtered(self) -> list[dict]:
        return list(self.diagnostics.get("candidate_but_filtered", ()))

    @property
    def knowledge_hits(self) -> list[Hit]:
        return [h for h in self.hits if h.store == KNOWLEDGE]

    @property
    def memory_hits(self) -> list[Hit]:
        return [h for h in self.hits if h.store == MEMORY]

    def evidence(self) -> list[dict]:
        """兼容旧 evidence 形状（id/text/source/kind），额外带 store/score。"""
        return [h.as_evidence() for h in self.hits]


class DualStoreRetriever:
    """统一调度两个库；只读，不写任何一边。"""

    def __init__(self, knowledge: KnowledgeStore, memory: MemoryStore,
                 *, threshold: float = 0.2, limit: int = 5):
        self.knowledge = knowledge
        self.memory = memory
        self.threshold = float(threshold)
        self.limit = int(limit)

    # --- 是否已部署（空库不等于缺知识） ---

    @property
    def provisioned(self) -> bool:
        return bool(len(self.knowledge) or len(self.memory)
                    or self.memory.episodes())

    def _score(self, need: Need, item) -> float:
        answers = getattr(item, "answers", ()) or ()
        if need.key and need.key in answers:
            return 1.0
        text = getattr(item, "text", "") or getattr(item, "content", "")
        return self.text_score(need.text, str(text))

    @staticmethod
    def text_score(a: str, b: str) -> float:
        """覆盖率问题不能只看对称相似度。

        一个两字的需求（「滑点」）撞上一整段文档，Jaccard 会被文档长度稀释到
        0.1 以下，看上去像没命中。这里取 max(Jaccard, 需求覆盖率)：
        文档把需求覆盖了多少，才是「这个未知项被回答了吗」该问的问题。
        """
        A, B = bigrams(a), bigrams(b)
        if not A or not B:
            return 0.0
        inter = len(A & B)
        jaccard = inter / len(A | B)
        coverage = inter / len(A)
        return max(jaccard, coverage)

    def retrieve(self, needs: Sequence[Need] = (),
                 *, now: float | None = None) -> RetrievalBundle:
        needs = tuple(needs)
        k_items = self.knowledge.candidates(now)
        m_items = self.memory.candidates(now)
        stale_k = [d for d in self.knowledge.documents()
                   if not d.is_effective(now)]
        stale_m = [r for r in self.memory.all_records() if not r.is_valid(now)]

        k_covered: list[str] = []
        m_covered: list[str] = []
        k_best: dict[int, float] = {}
        m_best: dict[int, float] = {}
        k_answers: dict[int, list[str]] = {}
        m_answers: dict[int, list[str]] = {}
        valid_best: dict[str, float] = {}   # 有效候选里的最高分（含未过门槛的）
        stale_best: dict[str, float] = {}   # 失效候选里的最高分

        for need in needs:
            for i, doc in enumerate(k_items):
                s = self._score(need, doc)
                valid_best[need.key] = max(valid_best.get(need.key, 0.0), s)
                if s >= self.threshold:
                    k_best[i] = max(k_best.get(i, 0.0), s)
                    k_answers.setdefault(i, []).append(need.key)
                    if need.key not in k_covered:
                        k_covered.append(need.key)
            for j, rec in enumerate(m_items):
                s = self._score(need, rec)
                valid_best[need.key] = max(valid_best.get(need.key, 0.0), s)
                if s >= self.threshold:
                    m_best[j] = max(m_best.get(j, 0.0), s)
                    m_answers.setdefault(j, []).append(need.key)
                    if need.key not in m_covered:
                        m_covered.append(need.key)
            for doc in stale_k:
                s = self._score(need, doc)
                if s >= self.threshold:
                    stale_best[need.key] = max(
                        stale_best.get(need.key, 0.0), s)
            for rec in stale_m:
                s = self._score(need, rec)
                if s >= self.threshold:
                    stale_best[need.key] = max(
                        stale_best.get(need.key, 0.0), s)

        hits: list[Hit] = []
        for i, score in sorted(k_best.items(), key=lambda kv: -kv[1]):
            hits.append(Hit(KNOWLEDGE, k_items[i], score,
                            tuple(k_answers.get(i, ()))))
        for j, score in sorted(m_best.items(), key=lambda kv: -kv[1]):
            hits.append(Hit(MEMORY, m_items[j], score,
                            tuple(m_answers.get(j, ()))))
        hits = hits[: max(1, self.limit) * 2]

        # --- 缺口诊断：expired（有但失效）/ filtered（有但没过门槛）/ missing ---
        gap_keys = [n.key for n in needs
                    if n.key not in k_covered and n.key not in m_covered]
        kinds: dict[str, str] = {}
        for key in gap_keys:
            if key in stale_best:
                kinds[key] = GapKind.EXPIRED.value
            elif valid_best.get(key, 0.0) > 0.0:
                kinds[key] = GapKind.FILTERED.value
            else:
                kinds[key] = GapKind.MISSING.value
        diagnosis = self._dominant(kinds)

        filtered = self._describe_filtered(
            needs, kinds, k_items, m_items, stale_k, stale_m, now)
        severity = max([e.get("severity", 0.0) for e in filtered
                        if e["reason"] == "expired"] or [0.0])
        if filtered:
            logger.info("candidate_but_filtered %s", filtered)

        coverage = compute_coverage(
            [n.key for n in needs], k_covered, m_covered,
            diagnosis=diagnosis, severity=severity)
        return RetrievalBundle(
            tuple(hits), coverage, needs,
            provisioned=self.provisioned,
            diagnostics={"candidate_but_filtered": filtered,
                         "gap_kinds": kinds})

    @staticmethod
    def _dominant(kinds: dict[str, str]) -> GapKind:
        """多个缺口混合时的主诊断。

        优先级 EXPIRED > FILTERED > MISSING：过期项是最接近可修的
        （只差一次重新验证），值得先把这条路径点亮。
        """
        vals = set(kinds.values())
        if not vals:
            return GapKind.NONE
        if GapKind.EXPIRED.value in vals:
            return GapKind.EXPIRED
        if GapKind.FILTERED.value in vals:
            return GapKind.FILTERED
        return GapKind.MISSING

    @staticmethod
    def expiry_severity(item, now: float | None = None) -> float:
        """过期严重度：刚过期≈0，过期 30 天及以上封顶 1。"""
        end = getattr(item, "effective_to", None)
        if end is None:
            end = getattr(item, "valid_to", None)
        if not end:
            return 0.0
        age = (time.time() if now is None else now) - float(end)
        if age <= 0:
            return 0.0
        return min(1.0, age / (30.0 * 86400.0))

    def _describe_filtered(self, needs: Sequence[Need], kinds: dict[str, str],
                           k_items, m_items, stale_k, stale_m,
                           now: float | None) -> list[dict]:
        """只对落在 gap 里的未知项记录「本来有戏但被挡下」的候选。"""
        out: list[dict] = []
        for need in needs:
            kind = kinds.get(need.key)
            if kind == GapKind.EXPIRED.value:
                for doc in stale_k:
                    if self._score(need, doc) >= self.threshold:
                        out.append({"need": need.key, "store": KNOWLEDGE,
                                    "ref": doc.ref, "reason": "expired",
                                    "severity": round(
                                        self.expiry_severity(doc, now), 3)})
                for rec in stale_m:
                    if self._score(need, rec) >= self.threshold:
                        out.append({"need": need.key, "store": MEMORY,
                                    "ref": rec.key, "reason": "expired",
                                    "severity": round(
                                        self.expiry_severity(rec, now), 3)})
            elif kind == GapKind.FILTERED.value:
                for doc in k_items:
                    s = self._score(need, doc)
                    if 0.0 < s < self.threshold:
                        out.append({"need": need.key, "store": KNOWLEDGE,
                                    "ref": doc.ref, "reason": "low_score",
                                    "score": round(s, 4)})
                for rec in m_items:
                    s = self._score(need, rec)
                    if 0.0 < s < self.threshold:
                        out.append({"need": need.key, "store": MEMORY,
                                    "ref": rec.key, "reason": "low_score",
                                    "score": round(s, 4)})
        return out
