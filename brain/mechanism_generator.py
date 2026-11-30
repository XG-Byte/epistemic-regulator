# -*- coding: utf-8 -*-
"""通用机制族生成候选方案；不按题型写 handler。"""
from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass
class MechanismOption:
    id: str
    family: str
    name: str
    mechanism: str
    legal: str = "unknown"
    capital_required: str = ""
    time_per_week: str = ""
    skills: str = ""
    gross_return: str = ""
    survival_cost: str = ""
    net_return: str = ""
    ruin_risk: str = "unknown"
    probability: str = ""
    payback_period: str = ""
    financing_path: str = ""
    min_viable_scale: str = ""
    risk_adjusted_return: str = ""
    execution_steps: list[str] = field(default_factory=list)
    cost_break_even: str = ""
    kill_criteria: str = ""
    evidence: str = ""
    source: str = "template"


FAMILIES = [
    ("labor", "劳动/技能变现", "出售时间与技能，换取现金流",
     "低", "接单/兼职/服务交付，按单收款"),
    ("arbitrage", "套利/信息差", "低买高卖或利用信息差",
     "中", "找价差、周转、控制库存"),
    ("production", "产品/内容", "做可复制产品、内容或课程",
     "中高", "选题、制作、获客、复购"),
    ("leverage", "借力/外包", "用他人时间或资源放大",
     "中高", "获客后外包交付，赚差价"),
    ("compounding", "复利/长期积累", "用时间和再投资滚雪球",
     "低", "稳定现金流再投入"),
    ("trading", "交易/投机", "承担市场波动换取收益",
     "极高", "仓位、止损、风控；可能归零"),
    ("competition", "竞赛/赏金", "用技能赢取奖金或赏金",
     "中", "选择赛道、提交、复盘"),
]


def _template_options() -> list[MechanismOption]:
    out = []
    for i, (fid, name, mech, risk, execution) in enumerate(FAMILIES):
        out.append(MechanismOption(
            id="tpl-%d" % i, family=fid, name=name, mechanism=mech,
            legal="unknown", ruin_risk=risk,
            execution_steps=[execution],
            source="template"))
    return out


class MechanismGenerator:
    def __init__(self, llm=None):
        self.llm = llm

    def generate(self, task: str, frame=None, constraints=None,
                 max_options: int = 10) -> list[MechanismOption]:
        if self.llm is not None:
            options = self._generate_llm(task, frame, constraints,
                                         max_options)
            if options:
                return options
        return _template_options()

    def _generate_llm(self, task, frame, constraints, max_options):
        ctx = "\n".join("- " + c.text for c in (constraints or []))
        prompt = (
            "按通用机制族生成候选方案，不要按题型套模板。\n"
            "机制族：labor/arbitrage/production/leverage/compounding/"
            "trading/competition。\n"
            "任务：%s\n目标帧：%s\n已知约束：\n%s\n"
            "每条给 JSON：id/family/name/mechanism/legal/capital_required/"
            "time_per_week/skills/gross_return/ruin_risk/payback_period/"
            "financing_path/min_viable_scale/risk_adjusted_return/"
            "execution_steps/cost_break_even/kill_criteria。\n"
            "不要生成违法方案；高风险必须标 ruin_risk=high。"
            "只输出 JSON 数组。" % (task, frame, ctx))
        raw = self.llm.complete(prompt)
        start, end = raw.find("["), raw.rfind("]")
        if start < 0 or end < 0:
            return []
        try:
            data = json.loads(raw[start:end + 1])
        except Exception:
            return []
        out = []
        for d in data[:max_options]:
            if not isinstance(d, dict):
                continue
            name = str(d.get("name", "")).strip()
            mech = str(d.get("mechanism", "")).strip()
            if not name or not mech:
                continue
            out.append(MechanismOption(
                id=str(d.get("id", "")),
                family=str(d.get("family", "unknown")),
                name=name, mechanism=mech,
                legal=str(d.get("legal", "unknown")),
                capital_required=str(d.get("capital_required", "")),
                time_per_week=str(d.get("time_per_week", "")),
                skills=str(d.get("skills", "")),
                gross_return=str(d.get("gross_return", "")),
                survival_cost=str(d.get("survival_cost", "")),
                net_return=str(d.get("net_return", "")),
                ruin_risk=str(d.get("ruin_risk", "unknown")),
                probability=str(d.get("probability", "")),
                payback_period=str(d.get("payback_period", "")),
                financing_path=str(d.get("financing_path", "")),
                min_viable_scale=str(d.get("min_viable_scale", "")),
                risk_adjusted_return=str(d.get("risk_adjusted_return", "")),
                execution_steps=[str(x) for x in
                                 (d.get("execution_steps") or [])],
                cost_break_even=str(d.get("cost_break_even", "")),
                kill_criteria=str(d.get("kill_criteria", "")),
                evidence=str(d.get("evidence", "")),
                source="llm"))
        return out
