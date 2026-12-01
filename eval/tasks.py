# -*- coding: utf-8 -*-
"""评测用的合成任务集。

每个任务 = K 个 need。按「严重度」比例把 need 分成四类：

  OK       库里有、有效、分数过门槛      → 期望动作：直接用
  EXPIRED  库里有、但已过有效期          → 期望动作：tool（去源头重验证）
  FILTERED 库里有、但分数低于门槛        → 期望动作：retrieve（换检索式重查）
  MISSING  库里根本没有                  → 期望动作：ask

固定种子，保证可复现。不调任何 LLM —— 这里测的是机制，不是模型。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

# 检索门槛。设得比默认 0.2 高，好让「只命中一半」的条目落进 FILTERED。
THRESHOLD = 0.6
K_PER_TASK = 6

# 四类缺口在「问题 need」中的分配比例
SPLIT = ("expired", "filtered", "missing")


@dataclass
class TaskSpec:
    """一个任务需要什么、库里该有什么。"""
    task_id: str
    needs: list[tuple[str, str]]            # (need_key, need_label)
    kinds: dict[str, str]                   # need_key -> ok/expired/filtered/missing
    fresh_text: dict[str, str] = field(default_factory=dict)   # 重验证后可用的正文


# 每个 need 用两个互不重叠的独立词。
# 坑：早期用 alpha0/beta0、alpha1/beta1，共享 "alpha"/"beta" 的 bigram，
# 一个文档会同时“回答”所有 need（score 1.0），gap 永远是空 —— 曲线会全部是 1.0。
WORDS = ("zephyr", "quartz", "mimosa", "vellum", "orphic", "talweg",
         "brimox", "cypher", "dynamo", "fuscous", "gambit", "halcyon",
         "ibex", "jovial", "kelvin", "lucent", "magnet", "nimbus",
         "oxygen", "plasma", "quiver", "radian", "syntax", "utmost")


def _need_token(i: int) -> tuple[str, str]:
    """第 i 个 need 的 (key, label)：两个独立词 + 序号，保证跨 need 无重叠。"""
    a = WORDS[(i * 2) % len(WORDS)]
    b = WORDS[(i * 2 + 1) % len(WORDS)]
    return ("k%d" % i, "%s%d %s%d" % (a, i, b, i))


def make_task(rng: random.Random, task_id: str, severity: float) -> TaskSpec:
    """严重度 = 问题 need 的占比（0.0 全正常，1.0 全有问题）。"""
    needs, kinds, fresh = [], {}, {}
    n_bad = int(round(severity * K_PER_TASK))
    bad_idx = set(rng.sample(range(K_PER_TASK), n_bad))

    for i in range(K_PER_TASK):
        key, label = _need_token(i)
        needs.append((key, label))
        if i not in bad_idx:
            kinds[key] = "ok"
        else:
            kinds[key] = rng.choice(SPLIT)
        # 按 label 建索引：KnowledgeRefresher.verify(need, ...) 传进来的是 need.text
        fresh[label] = "%s 的 2024 版定义" % label
    return TaskSpec(task_id=task_id, needs=needs, kinds=kinds, fresh_text=fresh)
