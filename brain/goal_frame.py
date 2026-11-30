# -*- coding: utf-8 -*-
"""通用目标帧与找漏器：不依赖题型 handler。"""
from __future__ import annotations

import re
from dataclasses import dataclass

MONEY_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(元|块|万|美元)")
HORIZON_RE = re.compile(
    r"([0-9一二三四五六七八九十两]+)\s*(天|周|个月|月|年)")
TARGET_WORDS = ("做到", "达到", "变成", "赚到", "涨到", "变成")

GOAL_MARKERS = ("目标", "做到", "达到", "变成", "赚到", "资金", "存钱",
                "赚", "两个月", "三个月", "计划", "方案", "安排")


@dataclass
class GoalFrame:
    current: float | None = None
    target: float | None = None
    horizon: str = ""
    unit: str = ""
    raw: str = ""

    @property
    def is_goal(self) -> bool:
        return self.target is not None or bool(self.horizon)


def parse_goal(task: str) -> GoalFrame:
    t = task or ""
    monies = [(float(m.group(1)), m.group(2)) for m in MONEY_RE.finditer(t)]
    current = monies[0][0] if monies else None
    unit = monies[0][1] if monies else ""
    target = None
    for m in MONEY_RE.finditer(t):
        tail = t[m.end():m.end() + 8]
        head = t[max(0, m.start() - 8):m.start()]
        if any(w in head for w in TARGET_WORDS):
            target = float(m.group(1))
            unit = m.group(2)
            break
    if target is None and len(monies) >= 2:
        target = monies[1][0]
        unit = monies[1][1]
    horizon = ""
    hm = HORIZON_RE.search(t)
    if hm:
        horizon = hm.group(0)
    return GoalFrame(current, target, horizon, unit, t)


def should_analyze(task: str) -> bool:
    """通用判断：是否值得走“拆目标/找漏/提问”，而不是题型识别。"""
    t = task or ""
    if len(t.strip()) < 6:
        return False
    if any(w in t for w in ("怎么", "如何", "是否", "多少", "最大", "最优")):
        return True
    if any(w in t for w in GOAL_MARKERS):
        return True
    return bool(HORIZON_RE.search(t) and MONEY_RE.search(t))


class GapAnalyzer:
    def __init__(self, extractor):
        self.extractor = extractor

    def analyze(self, task: str, existing):
        return self.extractor.find_missing(task, existing)
