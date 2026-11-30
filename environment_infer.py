# -*- coding: utf-8 -*-
"""环境推断：从对话文本推断 Environment（规则版，可替换为模型版）。"""
from __future__ import annotations

from dataclasses import dataclass, field

from evoc_engine import Environment


@dataclass
class Inference:
    env: Environment
    confidence: float
    cues: list[str] = field(default_factory=list)
    needs_confirmation: bool = False


RULES = {
    "student": ["作业", "考试", "学生", "学习", "讲解", "写过程", "步骤"],
    "decision": ["上线", "发布", "决策", "投资", "风险", "方案", "要不要", "取舍"],
    "engineer": ["实现", "代码", "工程", "部署", "接口", "测试环境", "重构"],
    "urgent": ["急", "马上", "今天", "截止", "尽快"],
    "high_stakes": ["钱", "投资", "医疗", "安全", "上线", "风险", "合同"],
    "casual": ["随便", "聊聊", "推荐", "好奇", "看看"],
}


def _count(text: str, keys: list[str]) -> int:
    return sum(1 for k in keys if k in text)


def infer_environment(text: str) -> Inference:
    cues = []
    role = "casual"
    purpose = "curious"
    stakes = "low"
    time = "normal"
    output = "single"
    ambiguity = "ok"
    lambda_h = 0.5

    n_student = _count(text, RULES["student"])
    n_decision = _count(text, RULES["decision"])
    n_engineer = _count(text, RULES["engineer"])
    n_urgent = _count(text, RULES["urgent"])
    n_high = _count(text, RULES["high_stakes"])
    n_casual = _count(text, RULES["casual"])

    if n_student:
        role, purpose, output = "student", "learn", "process"
        lambda_h = 2.0
        cues.append("student")
    elif n_decision:
        role, purpose, output = "decision-maker", "decide", "branch"
        lambda_h = 5.0
        cues.append("decision")
    elif n_engineer:
        role, purpose, output = "engineer", "execute", "single"
        stakes = "medium"
        lambda_h = 2.0
        cues.append("engineer")
    elif n_casual:
        role, purpose, output = "casual", "curious", "single"
        lambda_h = 0.5
        cues.append("casual")

    if n_high:
        stakes = "high"
        ambiguity = "must"
        cues.append("high_stakes")
    if n_urgent:
        time = "urgent"
        lambda_h = max(lambda_h, 5.0)
        cues.append("urgent")

    confidence = min(1.0, 0.2 * len(cues))
    needs_confirmation = confidence < 0.5 and stakes == "high"

    env = Environment(
        role=role, purpose=purpose, stakes=stakes, time=time,
        output=output, ambiguity=ambiguity, lambda_h=lambda_h,
    )
    return Inference(env=env, confidence=confidence, cues=cues,
                     needs_confirmation=needs_confirmation)
