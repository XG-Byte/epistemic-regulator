# -*- coding: utf-8 -*-
"""检索驱动的机制生成：不再用模板当答案。"""
from __future__ import annotations

import json

from .mechanism_generator import MechanismOption


class RetrievalGenerator:
    def __init__(self, llm, memory, k: int = 3):
        self.llm = llm
        self.memory = memory
        self.k = k
        self.last_raw = ""

    def generate(self, task: str, frame=None, constraints=None,
                 max_options: int = 3) -> list[MechanismOption]:
        hits = self.memory.search(task, k=self.k)
        ctx = "\n".join(
            "- [%s] %s" % (h.get("id", ""), h.get("text", ""))
            for h in hits) or "（知识库无命中）"
        cs = "\n".join("- " + c.text for c in (constraints or []))
        prompt = (
            "你是机制生成器。先使用检索到的知识，再给具体候选，不要只给类别。\n"
            "任务：%s\n已知约束：\n%s\n检索到的知识：\n%s\n"
            "生成 2-3 条具体候选，每条必须说明动作、对象、成本/风险；"
            "mechanism 不超过 60 字，execution_steps 最多 3 条。\n"
            "每条给 JSON：id/name/mechanism/capital_required/time_per_week/"
            "skills/gross_return/ruin_risk/execution_steps/"
            "cost_break_even/kill_criteria/evidence。\n"
            "evidence 填引用的知识 id；没有知识依据就填 hypothesis。\n"
            "只输出 JSON 数组。" % (task, cs, ctx))
        raw = self.llm.complete(prompt, max_tokens=700)
        self.last_raw = raw
        start, end = raw.find("["), raw.rfind("]")
        if start < 0:
            return []
        data = None
        if end > start:
            try:
                data = json.loads(raw[start:end + 1])
            except Exception:
                data = None
        if data is None:
            last = raw.rfind("}")
            if last > start:
                try:
                    data = json.loads(raw[start:last + 1] + "]")
                except Exception:
                    data = None
        if not isinstance(data, list):
            return []
        out = []
        known = {h.get("id") for h in hits}
        for d in data[:max_options]:
            if not isinstance(d, dict):
                continue
            name = str(d.get("name", "")).strip()
            mech = str(d.get("mechanism", "")).strip()
            if not name or not mech:
                continue
            ev = str(d.get("evidence", "hypothesis"))
            out.append(MechanismOption(
                id=str(d.get("id", "")),
                family=str(d.get("family", "retrieved")),
                name=name, mechanism=mech,
                capital_required=str(d.get("capital_required", "")),
                time_per_week=str(d.get("time_per_week", "")),
                skills=str(d.get("skills", "")),
                gross_return=str(d.get("gross_return", "")),
                ruin_risk=str(d.get("ruin_risk", "unknown")),
                execution_steps=[str(x) for x in
                                 (d.get("execution_steps") or [])],
                cost_break_even=str(d.get("cost_break_even", "")),
                kill_criteria=str(d.get("kill_criteria", "")),
                evidence=ev,
                source="retrieval" if ev in known else "hypothesis"))
        return out
