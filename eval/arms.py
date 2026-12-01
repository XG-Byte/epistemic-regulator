# -*- coding: utf-8 -*-
"""三个对照臂。

  ours        完整机制：诊断 → 分型动作（tool / retrieve / ask）
  no_repair   不做修复：过期一律当缺失 → 只会去问人，把提问预算浪费在能自动修的地方
  scalar_rag  只有覆盖率一个数：检索到就答，检索不到也答（→ 编造）

三者共用同一批任务、同一套库、同一套检索与门槛，唯一差别是「拿到 gap 之后做什么」。
"""
from __future__ import annotations

import time

from brain.contracts import VerificationResult
from brain.dualstore import KnowledgeDoc, KnowledgeStore, MemoryStore
from brain.retrieval import DualStoreRetriever, Need
from brain.verify import KnowledgeRefresher
from evoc_engine import preferred_action

from tasks import THRESHOLD

# 与内核默认一致的动作成本（c_reason=0.10 / c_tool=0.05），ask 取更贵的值
COST_TOOL = 0.05
COST_RETRIEVE = 0.02
COST_ASK = 0.20
COST_BASE = 0.01          # 一次基础检索

MAX_ASKS = 1              # 对齐内核 max_asks=1
MAX_TOOL = 3              # 对齐内核 max_tool=3
MAX_ROUNDS = 6
RELAXED_THRESHOLD = 0.30  # 「换检索式重查」的等效操作：放宽门槛


class EvalVerifier:
    """确定性外部源：总能给出更高版本。"""

    def __init__(self, fresh: dict[str, str], cost: float = COST_TOOL):
        self.fresh = fresh
        self.cost = cost

    def verify(self, need, ref):
        text = self.fresh.get(need)
        if text is None:
            return VerificationResult(False, "", ref, self.cost, "eval")
        return VerificationResult(True, text, ref, self.cost, "eval",
                                  version="2024", signature="eval")


def build_stores(spec, now: float | None = None):
    """按任务规格种一个知识库；返回 (knowledge, memory)。"""
    now = time.time() if now is None else now
    k, m = KnowledgeStore(), MemoryStore()
    for key, label in spec.needs:
        kind = spec.kinds[key]
        if kind == "missing":
            continue
        doc_id = "%s_%s" % (spec.task_id, key)
        if kind == "filtered":
            text = "%s 的简述" % label.split()[0]      # 只含一半 → 落在门槛下
        else:
            text = "%s 的定义" % label
        expired = kind == "expired"
        k.ingest(KnowledgeDoc(
            doc_id=doc_id, section="chunk_01", text=text, version="v1",
            doc_version="2021" if expired else "2024",
            effective_to=(now - 40 * 86400) if expired else None))
    return k, m


class Budget:
    def __init__(self):
        self.spent = COST_BASE
        self.asks = 0
        self.tools = 0

    def take(self, amount: float) -> bool:
        self.spent += amount
        return True


def _needs(spec):
    return [Need(key, label) for key, label in spec.needs]


def _pick_expired(spec, gap):
    for key in gap:
        if spec.kinds.get(key) == "expired":
            return key
    return None


def _pick_filtered(spec, gap):
    for key in gap:
        if spec.kinds.get(key) == "filtered":
            return key
    return None


def _pick_missing(spec, gap):
    for key in gap:
        if spec.kinds.get(key) == "missing":
            return key
    return None


def run_arm(arm: str, spec) -> dict:
    """跑一个任务，返回每个 need 的落点与总成本。"""
    k, m = build_stores(spec)
    retriever = DualStoreRetriever(k, m, threshold=THRESHOLD, limit=5)
    needs = _needs(spec)
    budget = Budget()
    answered_by_user: set[str] = set()
    fixed: set[str] = set()
    threshold = THRESHOLD
    fabricated = False

    for _ in range(MAX_ROUNDS):
        retriever.threshold = threshold
        bundle = retriever.retrieve(needs)
        gap = set(bundle.coverage.gap) - answered_by_user - fixed
        if not gap:
            break

        if arm == "scalar_rag":
            # 只有覆盖率一个数：不修，直接答 → 剩下的全算编造
            fabricated = True
            break

        if arm == "no_repair":
            # 过期当缺失，只会问人
            if budget.asks < MAX_ASKS:
                target = _pick_missing(spec, gap) or _pick_expired(spec, gap)
                if target:
                    budget.asks += 1
                    budget.take(COST_ASK)
                    answered_by_user.add(target)
                    continue
            break

        if arm == "repair_scalar":
            # 消融臂：「有同样的修复回路，但没有类型信息」。
            # 它知道还有多少 need 没答（标量），却不知道该修哪个、该用哪种动作，
            # 于是只能按固定顺序盲试：放宽检索 -> 重验证 -> 问人。
            # 这正是「分型」要解决的那一刀 —— 用它来隔离「修复回路」本身的贡献。
            if threshold > RELAXED_THRESHOLD:
                threshold = RELAXED_THRESHOLD
                budget.take(COST_RETRIEVE)
                continue
            expired_any = [h for h in bundle.diagnostics.get("candidate_but_filtered", [])
                           if h.get("reason") == "expired"]
            if expired_any and budget.tools < MAX_TOOL:
                cand = expired_any[0]
                label = dict(spec.needs).get(cand["need"], cand["need"])
                refresher = KnowledgeRefresher(EvalVerifier(spec.fresh_text), k)
                result = refresher.verify(label, cand["ref"])
                budget.tools += 1
                budget.take(COST_TOOL)
                if result.is_updated:
                    fixed.add(cand["need"])
                continue
            if budget.asks < MAX_ASKS:
                target = next(iter(gap), None)          # 盲选：不问类型
                if target:
                    budget.asks += 1
                    budget.take(COST_ASK)
                    answered_by_user.add(target)
                    continue
            break

        # ---- ours ----
        # 主导动作不可用时按 tool -> retrieve -> ask 回退；
        # 「主导缺口」只决定优先级，不该因为某一类动作耗尽就放弃其它能修的地方。
        action = preferred_action(bundle.coverage, has_tool=True)
        if action == "tool" and (budget.tools >= MAX_TOOL or _pick_expired(spec, gap) is None):
            action = "retrieve" if _pick_filtered(spec, gap) else "ask"
        if action == "retrieve" and _pick_filtered(spec, gap) is None:
            action = "tool" if _pick_expired(spec, gap) else "ask"
        if action == "ask" and (budget.asks >= MAX_ASKS or _pick_missing(spec, gap) is None):
            if _pick_expired(spec, gap) and budget.tools < MAX_TOOL:
                action = "tool"
            elif _pick_filtered(spec, gap):
                action = "retrieve"
            else:
                break
        if action == "tool":
            target = _pick_expired(spec, gap)
            if target is None or budget.tools >= MAX_TOOL:
                break
            ref = [h for h in bundle.diagnostics.get("candidate_but_filtered", [])
                   if h.get("need") == target and h.get("reason") == "expired"]
            ref_obj = ref[0]["ref"] if ref else "%s_%s#chunk_01" % (spec.task_id, target)
            label = dict(spec.needs)[target]
            refresher = KnowledgeRefresher(EvalVerifier(spec.fresh_text), k)
            result = refresher.verify(label, ref_obj)
            budget.tools += 1
            budget.take(COST_TOOL)
            if result.is_updated:
                fixed.add(target)
            continue
        if action == "retrieve":
            target = _pick_filtered(spec, gap)
            if target is None or threshold <= RELAXED_THRESHOLD:
                break
            threshold = RELAXED_THRESHOLD
            budget.take(COST_RETRIEVE)
            continue
        if action == "ask":
            target = _pick_missing(spec, gap)
            if target is None or budget.asks >= MAX_ASKS:
                break
            budget.asks += 1
            budget.take(COST_ASK)
            answered_by_user.add(target)
            continue
        break

    # ---- 结算：每个 need 落到哪 ----
    retriever.threshold = threshold
    final = retriever.retrieve(needs)
    uncovered = set(final.coverage.gap) - answered_by_user - fixed
    total = len(needs)

    covered = total - len(uncovered)
    if arm == "scalar_rag":
        fabricated_n = len(uncovered)
        unknown_n = 0
    else:
        fabricated_n = 0 if not fabricated else len(uncovered)
        unknown_n = len(uncovered)

    return {
        "total": total,
        "covered": covered,
        "fabricated": fabricated_n,
        "unknown": unknown_n,
        "cost": round(budget.spent, 4),
        "asks": budget.asks,
        "tools": budget.tools,
    }
