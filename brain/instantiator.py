# -*- coding: utf-8 -*-
"""把检索到的知识实例化成具体机制候选。

定位：
    知识检索（memory.search）拿到的是「事实/规则」条目，还不是可执行的
    机制方案。本模块负责：有知识命中时，让 LLM 基于这些条目写出定制化
    候选（source="retrieved"，无依据时 "hypothesis"）；没有知识命中、
    或 LLM 不可用/输出不可解析时，退回 7 个模板族，并如实标记
    source="template_fallback"。

硬约束：
    - 模板兜底绝不能伪装成 retrieved：两者 source 字段不同，调用方可据此
      判断「这条方案到底有没有知识依据」。
    - 模块自包含，不写测试、不改动任何既有模块的行为。
"""
from __future__ import annotations

import json
import re

from .mechanism_generator import FAMILIES, MechanismOption

# 代码围栏：```json [...] ``` 或 ``` [...] ```
_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)
# 尾逗号：{"a": 1,} / [1, 2,]
_TRAILING_COMMA_RE = re.compile(r",\s*([\]}])")

# 单条候选必须给出的字段（沿用检索生成器的同一套契约）
_REQUIRED_FIELDS = (
    "id", "name", "mechanism", "capital_required", "time_per_week",
    "skills", "gross_return", "ruin_risk", "execution_steps",
    "cost_break_even", "kill_criteria", "evidence",
)


def _as_text(value) -> str:
    """把 LLM 可能给出的任意标量宽松转成字符串。"""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return "、".join(_as_text(v) for v in value if v is not None)
    if isinstance(value, dict):
        try:
            return json.dumps(value, ensure_ascii=False)
        except Exception:
            return str(value)
    return str(value).strip()


def _as_steps(value) -> list[str]:
    """execution_steps 兼容 list 与分号/换行分隔的字符串。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [s for s in (_as_text(v) for v in value) if s]
    text = _as_text(value)
    if not text:
        return []
    parts = re.split(r"[\n；;]+", text)
    return [p.strip(" -•\t") for p in parts if p.strip(" -•\t")]


def _constraint_text(item) -> str:
    """constraints 兼容 str / dict / 带 .text 的对象。"""
    if item is None:
        return ""
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        return _as_text(item.get("text") or item.get("content"))
    return _as_text(getattr(item, "text", item))


def _loads_loose(text: str):
    """解析 JSON；失败时只修最常见的尾逗号问题，其余不猜。"""
    try:
        return json.loads(text)
    except Exception:
        pass
    try:
        return json.loads(_TRAILING_COMMA_RE.sub(r"\1", text))
    except Exception:
        return None


def _json_candidates(raw: str) -> list[str]:
    """从可能夹带说明文字、代码围栏的输出里切出若干 JSON 片段。"""
    text = raw.strip()
    if not text:
        return []
    out: list[str] = []
    for m in _FENCE_RE.finditer(text):
        block = m.group(1).strip()
        if block:
            out.append(block)
    out.append(text)

    start, end = text.find("["), text.rfind("]")
    if start >= 0 and end > start:
        out.append(text[start:end + 1])

    # 数组被截断（缺最后的 ]）：补一个 ]
    start, end = text.find("["), text.rfind("}")
    if start >= 0 and end > start:
        out.append(text[start:end + 1] + "]")

    # 模型只吐了一个对象
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        out.append(text[start:end + 1])
    return out


def _parse_json_list(raw) -> list[dict]:
    """把原始输出解析成 dict 列表；容忍前后缀文字、代码围栏、尾逗号。"""
    if not raw or not isinstance(raw, str):
        return []

    # 优先 raw_decode：数组后面还有说明文字（甚至含 ] ）也能正确收尾
    idx = raw.find("[")
    if idx >= 0:
        try:
            data, _ = json.JSONDecoder().raw_decode(raw[idx:])
        except Exception:
            data = None
        if isinstance(data, list):
            items = [d for d in data if isinstance(d, dict)]
            if items:
                return items
        elif isinstance(data, dict) and (data.get("name")
                                         or data.get("mechanism")):
            return [data]

    for cand in _json_candidates(raw):
        data = _loads_loose(cand)
        if isinstance(data, list):
            items = [d for d in data if isinstance(d, dict)]
            if items:
                return items
        elif isinstance(data, dict) and (data.get("name")
                                         or data.get("mechanism")):
            return [data]
    return []


def _template_options() -> list[MechanismOption]:
    """7 个模板族；source 明确标成 template_fallback，不冒充 retrieved。"""
    out = []
    for i, (fid, name, mech, risk, execution) in enumerate(FAMILIES):
        out.append(MechanismOption(
            id="tpl-%d" % i, family=fid, name=name, mechanism=mech,
            legal="unknown", ruin_risk=risk,
            execution_steps=[execution],
            evidence="",
            source="template_fallback"))
    return out


class OptionInstantiator:
    """有知识 → LLM 定制实例化；无知识/失败 → 模板兜底（带来源标记）。"""

    def __init__(self, llm=None):
        self.llm = llm
        self.last_raw = ""
        self.last_fallback_reason = None

    # ------------------------------------------------------------------
    # 公开入口
    # ------------------------------------------------------------------
    def generate(self, task: str, retrieved_knowledge: list[dict],
                 constraints=None, max_options: int = 5
                 ) -> list[MechanismOption]:
        """生成机制候选。

        retrieved_knowledge 非空时走 LLM 实例化；为空、LLM 调用失败、
        或输出解析不出有效候选，则返回 7 个模板族（source="template_fallback"）。
        """
        self.last_raw = ""
        self.last_fallback_reason = None

        knowledge = [k for k in (retrieved_knowledge or [])
                     if isinstance(k, dict)]
        if not knowledge:
            return self._fallback("no_knowledge")
        if self.llm is None:
            return self._fallback("llm_unavailable")

        try:
            raw = self._call_llm(
                self._build_prompt(task, knowledge, constraints))
        except Exception:
            return self._fallback("llm_error")

        self.last_raw = raw if isinstance(raw, str) else ""
        parsed = _parse_json_list(self.last_raw)
        if not parsed:
            return self._fallback("parse_failed")

        known_ids = {_as_text(k.get("id")) for k in knowledge
                     if _as_text(k.get("id"))}
        options: list[MechanismOption] = []
        for item in parsed:
            opt = self._to_option(item, known_ids)
            if opt is not None:
                options.append(opt)

        if not options:
            return self._fallback("no_valid_options")

        limit = max_options if isinstance(max_options, int) and max_options > 0 \
            else 5
        return options[:limit]

    # ------------------------------------------------------------------
    # LLM 交互
    # ------------------------------------------------------------------
    def _call_llm(self, prompt: str) -> str:
        """默认给足 max_tokens；只接受单参数的 stub LLM 则降级重试。"""
        try:
            return self.llm.complete(prompt, max_tokens=1200)
        except TypeError:
            return self.llm.complete(prompt)

    @staticmethod
    def _build_prompt(task: str, knowledge: list[dict],
                      constraints=None) -> str:
        ctx = "\n".join(
            "- [%s] (%s) %s" % (_as_text(k.get("id")),
                                _as_text(k.get("kind")) or "knowledge",
                                _as_text(k.get("text")))
            for k in knowledge) or "（知识库无命中）"
        cs = "\n".join("- " + t for t in
                       (_constraint_text(c) for c in (constraints or []))
                       if t) or "（无显式约束）"
        return (
            "你是机制实例化器。请把检索到的知识落成可执行的具体候选，"
            "不要只给类别，也不要编造知识里没有的依据。\n"
            "任务：%s\n已知约束：\n%s\n检索到的知识：\n%s\n"
            "生成 2-5 条针对该任务的定制化候选；每条要写明动作、对象、"
            "成本/风险；mechanism 不超过 60 字，execution_steps 最多 3 条。\n"
            "每条给 JSON，字段固定为：%s。\n"
            "evidence 必须填上面引用到的知识 id；如果这条候选没有知识依据，"
            "evidence 就填 hypothesis。\n"
            "不要生成违法方案；可能归零的必须标 ruin_risk=high。\n"
            "只输出 JSON 数组，不要输出其他文字。"
            % (task, cs, ctx, "/".join(_REQUIRED_FIELDS)))

    # ------------------------------------------------------------------
    # 解析与兜底
    # ------------------------------------------------------------------
    def _to_option(self, d: dict,
                   known_ids: set[str]) -> MechanismOption | None:
        name = _as_text(d.get("name"))
        mech = _as_text(d.get("mechanism"))
        if not name or not mech:
            return None

        evidence = _as_text(d.get("evidence")) or "hypothesis"
        source = "retrieved" if self._cites_known(evidence, known_ids) \
            else "hypothesis"
        return MechanismOption(
            id=_as_text(d.get("id")),
            family=_as_text(d.get("family")) or "retrieved",
            name=name,
            mechanism=mech,
            legal=_as_text(d.get("legal")) or "unknown",
            capital_required=_as_text(d.get("capital_required")),
            time_per_week=_as_text(d.get("time_per_week")),
            skills=_as_text(d.get("skills")),
            gross_return=_as_text(d.get("gross_return")),
            ruin_risk=_as_text(d.get("ruin_risk")) or "unknown",
            execution_steps=_as_steps(d.get("execution_steps")),
            cost_break_even=_as_text(d.get("cost_break_even")),
            kill_criteria=_as_text(d.get("kill_criteria")),
            evidence=evidence,
            source=source)

    @staticmethod
    def _cites_known(evidence: str, known_ids: set[str]) -> bool:
        """evidence 里是否真的出现某个已知知识 id（按词边界匹配）。"""
        if not evidence or not known_ids:
            return False
        if evidence.strip().lower() in ("hypothesis", "none", "null", "无"):
            return False
        for kid in known_ids:
            if not kid:
                continue
            pattern = r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(kid)
            if re.search(pattern, evidence):
                return True
        return False

    def _fallback(self, reason: str) -> list[MechanismOption]:
        """模板兜底：来源如实标记，绝不写成 retrieved。"""
        self.last_fallback_reason = reason
        return _template_options()
