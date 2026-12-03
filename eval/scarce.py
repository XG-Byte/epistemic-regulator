# -*- coding: utf-8 -*-
"""稀缺预算 + 动作不通用 的对照实验。

为什么需要这个实验
------------------
上一版评测（run.py）里，`ours` 和盲选臂 `repair_scalar` 结果几乎一样。原因不是
「分型没用」，而是那套设置下**类型信息本来就多于所需**：

  * 三种动作互斥且成本有序（tool 0.05 < ask 0.20）；
  * 没有总预算上限，每个任务几乎都把三种动作轮了一遍。

于是「永远先做最便宜的可行动作」等价于「按类型选动作」。

这里制造两个条件，让类型真正可能有用：

  1. **动作不通用**：tool 只能修过期、retrieve 只能修被过滤、ask 只能修
     「用户确实知道」的那部分（每个任务约 60% 的 need 可问）。
  2. **预算稀缺**：单个任务总成本上限 0.25，且提问最多 1 次。动作不能全做，
     先花在对的地方才有区别。

再加一个臂 `per_need`：它就是评审建议的修法——**逐 need 定价再聚合**
（按「这个动作能修几个 / 要花多少」贪心选），而不是只看主导缺口类型。

四臂对照：
  ours        当前实现：主导缺口类型 → 一个动作（EXPIRED > FILTERED > MISSING）
  per_need    建议修法：逐 need 统计可修数量，按 可修数/成本 贪心
  blind       无类型信息：固定顺序 retrieve -> tool -> ask
  no_repair   不修：只问人
"""
from __future__ import annotations

import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
for p in (HERE, REPO):
    if p not in sys.path:
        sys.path.insert(0, p)

import arms  # noqa: E402
import tasks  # noqa: E402
from brain.dualstore import KnowledgeStore  # noqa: E402
from brain.retrieval import DualStoreRetriever, Need  # noqa: E402
from brain.verify import KnowledgeRefresher  # noqa: E402
from evoc_engine import preferred_action  # noqa: E402

STRICT = "--strict" in sys.argv

if STRICT:
    # 严格模式：预算只够做「一次」动作，且 tool 与 retrieve 成本相同。
    # 此时「选哪个动作」完全由「它能修几个」决定 —— 这是类型信息唯一可能有用的地方。
    MAX_COST = 0.06   # 基础检索 0.01 + 恰好一次动作
    MAX_ASKS = 1
    MAX_TOOL = 1
    MAX_ROUNDS = 1
    arms.COST_RETRIEVE = 0.05
else:
    MAX_COST = 0.25
    MAX_ASKS = 1
    MAX_TOOL = 2
    MAX_ROUNDS = 8
    arms.COST_RETRIEVE = 0.02
RELAXED = 0.30
ASKABLE_RATE = 0.6


def askable_map(spec, rng) -> dict[str, bool]:
    """哪些 need 的用户确实知道答案（ask 只对这部分有效）。"""
    return {key: rng.random() < ASKABLE_RATE for key, _ in spec.needs}


def run(arm: str, spec, askable: dict[str, bool]) -> dict:
    k, _ = arms.build_stores(spec)
    retriever = DualStoreRetriever(k, arms.MemoryStore(), threshold=tasks.THRESHOLD, limit=5)
    needs = [Need(key, label) for key, label in spec.needs]
    spent, asks, tools = 0.01, 0, 0
    fixed: set[str] = set()
    threshold = tasks.THRESHOLD
    labels = dict(spec.needs)

    def can_afford(c: float) -> bool:
        # 容差：0.01 + 0.05 = 0.06000000000000001，直接比会误判为买不起
        return spent + c <= MAX_COST + 1e-9

    for _ in range(MAX_ROUNDS):
        retriever.threshold = threshold
        bundle = retriever.retrieve(needs)
        gap = set(bundle.coverage.gap) - fixed
        if not gap:
            break

        if arm == "no_repair":
            if asks < MAX_ASKS and can_afford(arms.COST_ASK):
                cand = [g for g in gap if askable.get(g)]
                if not cand:
                    break
                asks += 1
                spent += arms.COST_ASK
                fixed.add(cand[0])
                continue
            break

        if arm == "blind":
            if threshold > RELAXED and can_afford(arms.COST_RETRIEVE):
                threshold = RELAXED
                spent += arms.COST_RETRIEVE
                continue
            stale = [h for h in bundle.diagnostics.get("candidate_but_filtered", [])
                     if h.get("reason") == "expired" and h["need"] in gap]
            if stale and tools < MAX_TOOL and can_afford(arms.COST_TOOL):
                fired = _verify(k, spec, labels, stale[0])
                tools += 1
                spent += arms.COST_TOOL
                if fired:
                    fixed.add(stale[0]["need"])
                continue
            if asks < MAX_ASKS and can_afford(arms.COST_ASK):
                cand = [g for g in gap if askable.get(g)]
                if not cand:
                    break
                asks += 1
                spent += arms.COST_ASK
                fixed.add(cand[0])
                continue
            break

        # ---- 需要类型信息的两个臂 ----
        n_exp = sum(1 for g in gap if spec.kinds.get(g) == "expired")
        n_fil = sum(1 for g in gap if spec.kinds.get(g) == "filtered")
        n_ask = sum(1 for g in gap if askable.get(g))
        n_ret = 0 if threshold <= RELAXED else n_fil

        if arm == "ours":
            action = preferred_action(bundle.coverage, has_tool=True)
            # 预算/可用性回退
            if action == "tool" and (not n_exp or tools >= MAX_TOOL or not can_afford(arms.COST_TOOL)):
                action = "retrieve" if n_ret else ("ask" if n_ask else "stop")
            if action == "retrieve" and not n_ret:
                action = "tool" if n_exp and tools < MAX_TOOL else ("ask" if n_ask else "stop")
            if action == "ask" and (not n_ask or asks >= MAX_ASKS or not can_afford(arms.COST_ASK)):
                action = "tool" if n_exp and tools < MAX_TOOL else ("retrieve" if n_ret else "stop")
        else:  # per_need：逐 need 统计后按「可修数 / 成本」贪心
            opts = []
            # 价值 = 这一次动作能修好几个 / 成本。
            # tool 一次只修一个（验证一条过期条目），ask 一次也只修一个；
            # retrieve 放宽门槛一次能把所有被过滤项一起修好 —— 只有它是批量的。
            if n_exp and tools < MAX_TOOL and can_afford(arms.COST_TOOL):
                opts.append((1.0 / arms.COST_TOOL, "tool"))
            if n_ret and can_afford(arms.COST_RETRIEVE):
                opts.append((float(n_fil) / arms.COST_RETRIEVE, "retrieve"))
            if n_ask and asks < MAX_ASKS and can_afford(arms.COST_ASK):
                opts.append((1.0 / arms.COST_ASK, "ask"))
            action = max(opts)[1] if opts else "stop"

        if action == "tool":
            stale = [h for h in bundle.diagnostics.get("candidate_but_filtered", [])
                     if h.get("reason") == "expired" and h["need"] in gap]
            if not stale or tools >= MAX_TOOL or not can_afford(arms.COST_TOOL):
                break
            fired = _verify(k, spec, labels, stale[0])
            tools += 1
            spent += arms.COST_TOOL
            if fired:
                fixed.add(stale[0]["need"])
            continue
        if action == "retrieve":
            if not n_ret or not can_afford(arms.COST_RETRIEVE):
                break
            threshold = RELAXED
            spent += arms.COST_RETRIEVE
            continue
        if action == "ask":
            cand = [g for g in gap if askable.get(g)]
            if not cand or asks >= MAX_ASKS or not can_afford(arms.COST_ASK):
                break
            asks += 1
            spent += arms.COST_ASK
            fixed.add(cand[0])
            continue
        break

    retriever.threshold = threshold
    final = retriever.retrieve(needs)
    uncovered = set(final.coverage.gap) - fixed
    # ask 修好的 need 从 gap 里去掉之后，final 仍会把它算进 gap，这里统一扣掉
    uncovered -= fixed
    total = len(needs)
    return {
        "total": total,
        "covered": total - len(uncovered),
        "unknown": len(uncovered),
        "cost": round(spent, 4),
    }


def _verify(store: KnowledgeStore, spec, labels, hit) -> bool:
    label = labels.get(hit["need"], hit["need"])
    refresher = KnowledgeRefresher(arms.EvalVerifier(spec.fresh_text), store)
    return refresher.verify(label, hit["ref"]).is_updated


SEVERITIES = (0.2, 0.4, 0.6, 0.8, 1.0)
ARMS = ("per_need", "ours", "blind", "no_repair")


def main() -> int:
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(argv[0]) if argv else 200
    print("稀缺预算 MAX_COST=%.2f  MAX_ASKS=%d  MAX_TOOL=%d  askable=%.0f%%\n"
          % (MAX_COST, MAX_ASKS, MAX_TOOL, ASKABLE_RATE * 100))
    print("%-5s %-10s %-9s %-9s %-9s" % ("sev", "arm", "coverage", "unknown", "cost"))
    for sev in SEVERITIES:
        rng = random.Random(77000 + int(sev * 100))
        specs = [(tasks.make_task(rng, "sc%d_%d" % (int(sev * 100), i), sev),
                  None) for i in range(n)]
        amap = []
        for spec, _ in specs:
            amap.append(askable_map(spec, rng))
        for arm in ARMS:
            cov = unk = cost = 0.0
            for (spec, _), askable in zip(specs, amap):
                r = run(arm, spec, askable)
                cov += r["covered"]
                unk += r["unknown"]
                cost += r["cost"]
            tot = sum(len(s.needs) for s, _ in specs)
            print("%-5.1f %-10s %-9.3f %-9.3f %-9.3f"
                  % (sev, arm, cov / tot, unk / tot, cost / n))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
