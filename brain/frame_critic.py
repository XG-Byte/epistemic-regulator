# -*- coding: utf-8 -*-
"""目标自洽性粗判：矛盾目标直接 reframe，不进入提问。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .goal_frame import GoalFrame

CN_NUM = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
          "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}


def horizon_months(text: str) -> float:
    m = re.search(r"([0-9一二三四五六七八九十两]+)\s*"
                  r"(天|周|个月|月|年)", text or "")
    if not m:
        return 0.0
    raw, unit = m.group(1), m.group(2)
    n = float(raw) if raw.isdigit() else float(CN_NUM.get(raw, 0))
    if unit == "天":
        return n / 30.0
    if unit == "周":
        return n / 4.0
    if unit == "年":
        return n * 12.0
    return n


@dataclass
class Critique:
    triggered: bool
    reason: str = ""
    multiple: float = 0.0
    months: float = 0.0
    alternatives: list[str] = field(default_factory=list)

    @property
    def has_quantitative_alternative(self) -> bool:
        return any(any(ch.isdigit() for ch in x) for x in self.alternatives)

    def to_dict(self) -> dict:
        return {"triggered": self.triggered, "reason": self.reason,
                "multiple": self.multiple, "months": self.months,
                "alternatives": self.alternatives,
                "has_quantitative_alternative":
                    self.has_quantitative_alternative}


def critique_goal(frame: GoalFrame) -> Critique:
    if not frame.is_goal or not frame.target or not frame.current:
        return Critique(False)
    multiple = frame.target / frame.current
    months = horizon_months(frame.horizon)
    if months <= 0:
        return Critique(False)
    if multiple >= 5 and months <= 6 or multiple >= 10 and months <= 12:
        return Critique(
            True,
            "目标量级与时间窗矛盾：%.1f 倍 / %.1f 个月" % (multiple, months),
            multiple, months,
            ["同期做到 1.2–1.5 倍（约 1200–1500 元）",
             "把 %.1f 倍拆到 12–18 个月" % multiple,
             "把现有资金当试错预算，目标改为 3 个月现金流"])
    return Critique(False)
