# -*- coding: utf-8 -*-
"""两件不同的「覆盖」：

1. 维度覆盖（历史层）：固定六维，缺哪维补哪维 —— ensure() / DIMENSIONS。
2. 检索覆盖（双库层）：一次检索到底命中了什么、还缺什么 —— CoverageResult。

两者不可混用：维度覆盖问「该问用户什么」，检索覆盖问「该不该花钱推理」。
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterable, Sequence

from constraint_extractor import Constraint

from .applicability import applicable_slots
from .goal_frame import GoalFrame

DIMENSIONS = ["environment_legal", "capability", "survival_cost",
              "resources", "time", "risk"]

QUESTIONS = {
    "environment_legal": ("你所在地区有哪些相关法律、税务或平台规则限制？",
                          "rule", "policy"),
    "capability": ("你具备哪些可变现的技能、经验或人脉渠道？",
                   "environment", "parameter"),
    "survival_cost": ("你每月必要生活开支、负债或家庭责任是多少？",
                      "environment", "parameter"),
    "resources": ("你目前可动用的资金、设备或库存有哪些？",
                  "environment", "parameter"),
    "time": ("你每天或每周能投入多少时间？",
             "environment", "parameter"),
    "risk": ("你能承受的最大本金损失比例是多少？",
             "environment", "preference"),
}

KEYWORDS = {
    "environment_legal": ("法律", "法规", "许可", "合规", "税务", "平台规则",
                          "当地", "牌照"),
    "capability": ("技能", "能力", "经验", "人脉", "渠道"),
    "survival_cost": ("生存", "生活开支", "必要支出", "必要开支", "负债",
                      "应急", "家庭责任"),
    "resources": ("本金", "资金", "设备", "库存", "预算", "结余"),
    "time": ("每天", "每周", "小时", "期限", "时间"),
    "risk": ("风险", "亏损", "承受", "归零"),
}


def infer_dimension(c: Constraint) -> str:
    if c.dimension in DIMENSIONS:
        return c.dimension
    text = c.text
    for dim, words in KEYWORDS.items():
        if any(w in text for w in words):
            return dim
    return ""


def ensure(task: str, frame: GoalFrame,
           constraints: list[Constraint]) -> list[Constraint]:
    """只对开放目标启用；每维要么已有约束，要么补一个通用问题。"""
    if not frame.is_goal:
        return constraints
    out = []
    for c in constraints:
        if not c.dimension:
            dim = infer_dimension(c)
            if dim:
                c = replace(c, dimension=dim)
        out.append(c)
    covered = {infer_dimension(c) for c in out}
    slots = applicable_slots(task, frame)
    is_money = frame.unit in ("元", "块", "万", "美元")
    for dim in DIMENSIONS:
        if dim in covered:
            continue
        if dim not in slots:
            continue
        if dim == "survival_cost" and not is_money:
            continue
        text, scope, kind = QUESTIONS[dim]
        out.append(Constraint(
            text=text, impact=0.8, uncertainty=0.8, resolvable=0.9,
            cluster=dim, is_root=True, source="coverage",
            scope=scope, owner="user", kind=kind, key=dim, dimension=dim))
    return out


# ============================================================
# 检索覆盖：一次双库检索的账本
# ============================================================

class GapKind(str, Enum):
    """缺口类型 —— 决定 EVOC 该走哪条修复路径。

    MISSING : 库里压根没有         → 补文档 / 问人，推理与重查都是徒劳
    EXPIRED : 库里有，但已失效     → 重新验证（tool）或带上旧值深挖（reason）
    FILTERED: 库里有且有效，但没过门槛 → 放宽条件再查一次（retrieve）
    NONE    : 没有缺口
    """
    NONE = "none"
    MISSING = "missing"
    EXPIRED = "expired"
    FILTERED = "filtered"

    @classmethod
    def of(cls, value) -> "GapKind":
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).lower())
        except ValueError:
            return cls.NONE


@dataclass(frozen=True)
class CoverageResult:
    """检索返回值。不再是单一 float —— 一个数说不出「缺的是知识还是记忆」。

    knowledge_hit / memory_hit 的统计口径是**被该库回答的未知项数量**，
    两者可以重叠（同一未知项被两库同时回答），因此
    knowledge_hit + memory_hit >= 已覆盖项数 >= 0。

    gap 里放的是**未被任何一库回答**的未知项 key（稳定标识，可直接回查）。

    diagnosis / severity 是 2026-12-01 追加的：光知道「缺」不够，
    还要知道「为什么缺」，否则 EVOC 只能一刀切地收敛到 Ask。
    """
    knowledge_hit: int = 0
    memory_hit: int = 0
    gap: tuple[str, ...] = ()
    diagnosis: GapKind = GapKind.NONE
    severity: float = 0.0        # 缺口严重度：EXPIRED 时等于过期程度 0..1

    def __post_init__(self) -> None:
        if int(self.knowledge_hit) < 0 or int(self.memory_hit) < 0:
            raise ValueError("命中数不能为负")
        object.__setattr__(self, "knowledge_hit", int(self.knowledge_hit))
        object.__setattr__(self, "memory_hit", int(self.memory_hit))
        object.__setattr__(self, "gap", tuple(self.gap))
        object.__setattr__(self, "diagnosis", GapKind.of(self.diagnosis))
        object.__setattr__(self, "severity",
                           max(0.0, min(1.0, float(self.severity or 0.0))))

    # --- 三个判据，正好对应 EVOC 的三条分支 ---

    @property
    def total_hit(self) -> int:
        return self.knowledge_hit + self.memory_hit

    @property
    def is_empty(self) -> bool:
        """两库都没命中（注意：EXPIRED/FILTERED 时也成立，只是原因不同）。"""
        return self.total_hit == 0

    @property
    def is_complete(self) -> bool:
        """有命中且没有缺口：可以直接作答，不必再花钱。"""
        return not self.gap

    @property
    def is_partial(self) -> bool:
        """有命中但仍有缺口：值得（且只值得）继续深挖。"""
        return self.total_hit > 0 and bool(self.gap)

    @property
    def is_missing(self) -> bool:
        return self.diagnosis is GapKind.MISSING

    @property
    def is_expired(self) -> bool:
        return self.diagnosis is GapKind.EXPIRED

    @property
    def is_filtered(self) -> bool:
        return self.diagnosis is GapKind.FILTERED

    @property
    def knowledge_only(self) -> bool:
        """只在知识库命中、记忆没有：说明是「有资料、没经验」。"""
        return self.knowledge_hit > 0 and self.memory_hit == 0

    @property
    def memory_only(self) -> bool:
        """只在记忆库命中、知识没有：说明是「有经验、没权威出处」。"""
        return self.memory_hit > 0 and self.knowledge_hit == 0

    def as_dict(self) -> dict:
        return {"knowledge_hit": self.knowledge_hit,
                "memory_hit": self.memory_hit,
                "gap": list(self.gap),
                "diagnosis": self.diagnosis.value,
                "severity": round(self.severity, 3)}

    def __str__(self) -> str:
        tail = "" if self.diagnosis is GapKind.NONE else "/%s" % (
            self.diagnosis.value.upper())
        return "CoverageResult(k=%d, m=%d, gap=%d%s)" % (
            self.knowledge_hit, self.memory_hit, len(self.gap), tail)


def compute_coverage(needs: Sequence[str],
                     knowledge_covered: Iterable[str] = (),
                     memory_covered: Iterable[str] = (),
                     *, diagnosis: GapKind = GapKind.NONE,
                     severity: float = 0.0) -> CoverageResult:
    """按「未知项被谁回答」结算覆盖率，并带上缺口诊断。

    needs              : 本次任务的未知项 key（保持顺序，用于稳定的 gap 顺序）
    knowledge_covered  : 被知识库回答的未知项 key
    memory_covered     : 被记忆库回答的未知项 key
    diagnosis/severity : 由 DualStoreRetriever 诊断后回填
    """
    order = [str(k) for k in needs]
    seen: list[str] = []
    for k in order:
        if k not in seen:
            seen.append(k)
    k_set = {str(x) for x in knowledge_covered}
    m_set = {str(x) for x in memory_covered}
    k_hit = [k for k in seen if k in k_set]
    m_hit = [k for k in seen if k in m_set]
    gap = tuple(k for k in seen if k not in k_set and k not in m_set)
    return CoverageResult(len(k_hit), len(m_hit), gap,
                          diagnosis=diagnosis if gap else GapKind.NONE,
                          severity=severity if gap else 0.0)

