# -*- coding: utf-8 -*-
"""机制适用性：维度是检索线索，不是每个目标的全集。"""
from __future__ import annotations

from .goal_frame import GoalFrame

MONEY_WORDS = ("元", "块", "万", "资金", "投资", "收益", "本金",
               "存钱", "理财", "赚", "亏损", "贷款", "借贷")
BUSINESS_WORDS = ("生意", "创业", "公司", "平台", "经营", "销售",
                  "合同", "雇佣", "许可", "交易", "开店", "进货")
LEARN_WORDS = ("学", "英语", "课程", "考试", "技能", "练习", "口语")


def applicable_slots(task: str, frame: GoalFrame | None) -> set[str]:
    """返回该目标适用的 unknown 槽；非开放目标返回空。"""
    if frame is None or not frame.is_goal:
        return set()
    t = task or ""
    slots = {"capability", "time", "target"}
    money = (frame.unit in ("元", "块", "万", "美元")
             or any(w in t for w in MONEY_WORDS))
    business = any(w in t for w in BUSINESS_WORDS)
    learn = any(w in t for w in LEARN_WORDS)

    if money or business:
        slots |= {"resources", "survival_cost", "environment_legal",
                  "risk", "income"}
    if learn:
        slots |= {"baseline", "target", "time", "capability"}
    return slots
