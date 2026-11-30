# -*- coding: utf-8 -*-
"""ConstraintExtractor：抽取 → 找漏 → 默认偏置惩罚 → 聚类选根 → 过滤。

对应 MEMORY_DESIGN.md §11.8。
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, replace
from typing import Protocol

from brain.goal_frame import GapAnalyzer, parse_goal, should_analyze

from evoc_engine import Assumption, EVOCEngine


# ============================================================
# 数据结构
# ============================================================

@dataclass
class Constraint:
    text: str
    impact: float
    uncertainty: float
    resolvable: float
    cluster: str = ""
    is_root: bool = False
    source: str = "extract"      # extract | missing
    options: list[str] = field(default_factory=list)
    scope: str = "environment"   # environment | rule | universal
    owner: str = "user"          # user | ai
    kind: str = "ambiguity"      # parameter|preference|definition|principle|policy|ambiguity|style
    key: str = ""                # 假设审计用的短键（如“靠墙”“正方形”）
    dimension: str = ""          # environment_legal|capability|survival_cost|resources|time|risk
    delta_u: float | None = None  # 敏感度测得的 delta；None 时才回退 impact
    delta_source: str = "impact_fallback"  # measured|impact_fallback|unmeasured

    @property
    def score(self) -> float:
        return self.impact * self.uncertainty * self.resolvable

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Constraint":
        return cls(**data)


# ============================================================
# LLM 接口
# ============================================================

class LLM(Protocol):
    def complete(self, prompt: str) -> str: ...


class MockLLM:
    """演示/测试用：只认篱笆题。"""

    EXTRACT = [
        {"text": "周长固定为20米", "impact": 0.95, "uncertainty": 0.10,
         "resolvable": 0.95, "cluster": "geometry", "is_root": False},
        {"text": "长和宽都必须为正数", "impact": 0.30, "uncertainty": 0.15,
         "resolvable": 0.92, "cluster": "geometry", "is_root": False},
        {"text": "目标是在周长固定下最大化面积", "impact": 0.90, "uncertainty": 0.05,
         "resolvable": 0.95, "cluster": "objective", "is_root": True},
        {"text": "可行域为 0<x<10 且 y=10−x", "impact": 0.85, "uncertainty": 0.10,
         "resolvable": 0.95, "cluster": "geometry", "is_root": False},
        {"text": "答案要给出最大面积数值与对应边长", "impact": 0.10, "uncertainty": 0.05,
         "resolvable": 0.95, "cluster": "output", "is_root": True},
    ]

    MISSING = [
        {"text": "四面围 vs 一面靠墙", "impact": 0.85, "uncertainty": 0.35,
         "resolvable": 0.90, "cluster": "wall", "is_root": True},
        {"text": "可借用墙/屏障长度是否足够", "impact": 0.85, "uncertainty": 0.45,
         "resolvable": 0.90, "cluster": "wall", "is_root": False},
        {"text": "矩形是否包含正方形", "impact": 0.55, "uncertainty": 0.40,
         "resolvable": 0.95, "cluster": "shape", "is_root": True},
        {"text": "边长是否必须为整数米或固定段长", "impact": 0.05, "uncertainty": 0.25,
         "resolvable": 0.90, "cluster": "discrete", "is_root": True},
        {"text": "是否预留门或出入口", "impact": 0.60, "uncertainty": 0.30,
         "resolvable": 0.85, "cluster": "physical", "is_root": False},
        {"text": "20米量内沿/外沿/中心线", "impact": 0.12, "uncertainty": 0.20,
         "resolvable": 0.90, "cluster": "physical", "is_root": False},
        {"text": "转角立柱/搭接是否占用", "impact": 0.10, "uncertainty": 0.30,
         "resolvable": 0.85, "cluster": "physical", "is_root": False},
        {"text": "施工损耗/埋入地下是否计入", "impact": 0.40, "uncertainty": 0.60,
         "resolvable": 0.85, "cluster": "physical", "is_root": True},
        {"text": "围合面积 vs 净种植面积", "impact": 0.35, "uncertainty": 0.20,
         "resolvable": 0.90, "cluster": "area", "is_root": True},
        {"text": "地块外部尺寸/退让/红线", "impact": 0.10, "uncertainty": 0.05,
         "resolvable": 0.10, "cluster": "site", "is_root": True},
        {"text": "是否与相邻菜地共用篱笆", "impact": 0.82, "uncertainty": 0.15,
         "resolvable": 0.90, "cluster": "shared", "is_root": True},
        {"text": "地形是否水平", "impact": 0.15, "uncertainty": 0.25,
         "resolvable": 0.90, "cluster": "site", "is_root": False},
        {"text": "长宽比/最小宽度/抗风限制", "impact": 0.65, "uncertainty": 0.20,
         "resolvable": 0.85, "cluster": "shape", "is_root": False},
        {"text": "长宽是否取实数连续值", "impact": 0.10, "uncertainty": 0.30,
         "resolvable": 0.90, "cluster": "discrete", "is_root": False},
        {"text": "最大值是否真正取到", "impact": 0.55, "uncertainty": 0.30,
         "resolvable": 0.90, "cluster": "existence", "is_root": True},
        {"text": "20米恰好用完 vs 最多可用", "impact": 0.05, "uncertainty": 0.30,
         "resolvable": 0.90, "cluster": "usage", "is_root": True},
    ]

    def complete(self, prompt: str) -> str:
        data = self.MISSING if "已有约束" in prompt else self.EXTRACT
        return json.dumps(data, ensure_ascii=False)


class DemoConstraintLLM(MockLLM):
    """dry-run 用：识别漫剧/生图任务，返回预置约束。"""

    COMIC_EXTRACT = [
        {"text": "恰好3个镜头", "impact": 0.8, "uncertainty": 0.1,
         "resolvable": 0.95, "cluster": "format", "is_root": True},
        {"text": "三镜都在雨夜", "impact": 0.6, "uncertainty": 0.1,
         "resolvable": 0.95, "cluster": "setting", "is_root": True},
        {"text": "主角怕猫要在画面可见", "impact": 0.9, "uncertainty": 0.2,
         "resolvable": 0.9, "cluster": "character", "is_root": True},
        {"text": "反派带黑猫", "impact": 0.8, "uncertainty": 0.2,
         "resolvable": 0.9, "cluster": "character", "is_root": False},
        {"text": "反转落在第3镜", "impact": 0.85, "uncertainty": 0.3,
         "resolvable": 0.85, "cluster": "reversal", "is_root": True},
    ]
    COMIC_MISSING = [
        {"text": "交付形态：文字/故事板/视频提示词", "impact": 0.8,
         "uncertainty": 0.7, "resolvable": 0.85, "cluster": "format",
         "is_root": True},
        {"text": "每镜时长与总时长", "impact": 0.6, "uncertainty": 0.6,
         "resolvable": 0.8, "cluster": "format", "is_root": False},
        {"text": "画风与画幅", "impact": 0.55, "uncertainty": 0.5,
         "resolvable": 0.8, "cluster": "style", "is_root": True},
        {"text": "反转机制：身份/因果/视角/胜负", "impact": 0.75,
         "uncertainty": 0.6, "resolvable": 0.8, "cluster": "reversal",
         "is_root": True},
        {"text": "是否允许对白/旁白", "impact": 0.4, "uncertainty": 0.4,
         "resolvable": 0.9, "cluster": "script", "is_root": True},
        {"text": "暴力/审查尺度", "impact": 0.5, "uncertainty": 0.4,
         "resolvable": 0.8, "cluster": "rating", "is_root": True},
    ]
    IMAGE_EXTRACT = [
        {"text": "必须出现机械猫", "impact": 0.9, "uncertainty": 0.2,
         "resolvable": 0.95, "cluster": "subject", "is_root": True},
        {"text": "赛博朋克风格", "impact": 0.7, "uncertainty": 0.2,
         "resolvable": 0.9, "cluster": "style", "is_root": True},
        {"text": "霓虹灯雨夜街道", "impact": 0.7, "uncertainty": 0.15,
         "resolvable": 0.9, "cluster": "setting", "is_root": True},
        {"text": "画面无文字/水印", "impact": 0.5, "uncertainty": 0.3,
         "resolvable": 0.9, "cluster": "quality", "is_root": True},
        {"text": "画幅比例", "impact": 0.6, "uncertainty": 0.5,
         "resolvable": 0.9, "cluster": "format", "is_root": True},
    ]
    IMAGE_MISSING = [
        {"text": "写实还是动画/赛璐璐", "impact": 0.7, "uncertainty": 0.7,
         "resolvable": 0.85, "cluster": "style", "is_root": True},
        {"text": "机械猫的材质/配色", "impact": 0.5, "uncertainty": 0.5,
         "resolvable": 0.8, "cluster": "subject", "is_root": False},
        {"text": "是否允许文字/海报", "impact": 0.4, "uncertainty": 0.4,
         "resolvable": 0.9, "cluster": "quality", "is_root": False},
        {"text": "是否需要参考图/角色一致性", "impact": 0.7,
         "uncertainty": 0.6, "resolvable": 0.8, "cluster": "reference",
         "is_root": True},
    ]

    def complete(self, prompt: str) -> str:
        missing = "已有约束" in prompt
        if "机械猫" in prompt or "赛博朋克" in prompt:
            data = self.IMAGE_MISSING if missing else self.IMAGE_EXTRACT
        elif "3 镜头" in prompt or "分镜" in prompt:
            data = self.COMIC_MISSING if missing else self.COMIC_EXTRACT
        else:
            data = self.MISSING if missing else self.EXTRACT
        return json.dumps(data, ensure_ascii=False)


# ============================================================
# 抽取器
# ============================================================

EXTRACT_PROMPT = """请列出解决任务必须满足的约束（3-6 条）。
每条给 impact（0-1，改变答案的幅度）、uncertainty（0-1，题目里是否未确定）、
resolvable（0-1，用户能否直接回答）、cluster（短标签）、is_root（是否该簇的上游问题）。
每条再给 owner（user/ai）、scope（environment/rule/universal）、kind
（parameter/preference/definition/principle/policy/ambiguity/style）。
- style：解释深度、篇幅、语气、案例等输出风格，AI 应默认，不要问；
- environment：只对当前用户/现场成立，例如收入、风险偏好、能否靠墙；
- rule：法规/公司/领域规范，例如当地税率、报销制度；
- universal：定义/原理/通用事实，例如机会成本、矩形面积公式；这类 AI 应自己知道，不要问。
如果某条是二选一/多选一，请加 choice 字段：
"choice": {{"question": "是否……？", "options": ["选项A", "选项B"]}}
只输出 JSON 数组，不要解释。
任务：{task}"""

MISSING_PROMPT = """任务：{task}

已有约束：
{existing}

只找 **user-only、scope 为 environment 或 rule**、且会改变答案的限定条件。
不要列定义、原理、通用事实（universal）；那些由 AI 自己补全。
按固定维度扫一遍：资源、能力、环境、法律、成本、需求、风险、执行、证据；
每个维度问“缺了什么会让答案错”。
对每一条，先想清楚：**如果它不成立，最终答案会从什么变成什么**，
再据此给 impact（0-1，答案变化的幅度）；不要凭“感觉重要”打分。
每条给 item / impact / uncertainty / resolvable / cluster / is_root /
owner / scope / kind。
如果某条是二选一/多选一，请加 choice 字段：
"choice": {{"question": "是否……？", "options": ["选项A", "选项B"]}}
只输出 JSON 数组，不要解释。"""

DEFAULT_WORDS = ["默认", "通常", "一般", "按理", "应该", "习惯",
                 "不考虑", "视为", "假定", "约定", "四边均由"]
QUESTION_WORDS = ["是否", "还是", "要不要", "该不该", "多少", "怎么",
                  "如何", "？", "?"]


def _bigrams(s: str) -> set[str]:
    s = "".join(ch for ch in s if "\u4e00" <= ch <= "\u9fff" or ch.isalnum())
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _similarity(a: str, b: str) -> float:
    A, B = _bigrams(a), _bigrams(b)
    return len(A & B) / max(len(A | B), 1)


class ConstraintExtractor:
    def __init__(self, llm=None, tau: float = 0.25, min_impact: float = 0.7,
                 missing_bias: float = 1.5, default_bias: float = 1.3,
                 lambda_c: float = 1.0, resample_gain: float = 0.3,
                 resample_cost: float = 0.1, trigger: str = "v1",
                 fast: bool = False):
        self.llm = llm or MockLLM()
        self.fast = fast
        self._cache = {}
        self._missing_calls = 0
        self.last_coverage = 0.0
        self.tau = tau
        self.min_impact = min_impact
        self.missing_bias = missing_bias
        self.default_bias = default_bias
        self.lambda_c = lambda_c
        self.resample_gain = resample_gain
        self.resample_cost = resample_cost
        self.trigger = trigger
        self.last_stats: dict = {}

    # --- 1. 抽取（支持多次采样 + EVOC 判定） ---

    def extract(self, task: str, num_samples: int = 1,
                lambda_c: float | None = None) -> list[Constraint]:
        lc = self.lambda_c if lambda_c is None else lambda_c
        batches = [self._extract_once(task)]
        while (len(batches) < max(1, num_samples)
               and self._should_resample(batches, lc)):
            batches.append(self._extract_once(task))
        merged = self._merge(batches)
        self.last_stats = {
            "samples": len(batches),
            "raw": sum(len(b) for b in batches),
            "merged": len(merged),
        }
        return merged

    def _extract_once(self, task: str) -> list[Constraint]:
        key = hashlib.sha1(task.encode("utf-8")).hexdigest()
        if self.fast and key in self._cache:
            return [replace(c) for c in self._cache[key]]
        raw = self.llm.complete(EXTRACT_PROMPT.format(task=task))
        out = self._parse(raw, source="extract")
        if self.fast:
            self._cache[key] = out
        return [replace(c) for c in out]

    def _should_resample(self, batches: list[list[Constraint]],
                         lambda_c: float) -> bool:
        items = [c for b in batches for c in b]
        n = len(items)
        max_impact = max((c.impact for c in items), default=0.0)

        if self.trigger == "v2":
            max_unc = max((c.uncertainty for c in items), default=0.0)
            has_question = any(self._is_question_constraint(c) for c in items)
            needs = (n < 3 or max_impact < 0.5
                     or max_unc < 0.6 or not has_question)
            if not needs:
                return False
        else:
            if n >= 3 and max_impact >= 0.5:
                return False

        # EVOC：期望增益 - 算力价格 × 成本
        return self.resample_gain - lambda_c * self.resample_cost > 0

    def _merge(self, batches: list[list[Constraint]]) -> list[Constraint]:
        out: list[Constraint] = []
        for batch in batches:
            for c in batch:
                dup = next((x for x in out if _similarity(x.text, c.text) >= 0.8),
                           None)
                if dup is None:
                    out.append(c)
                elif c.impact > dup.impact:
                    out[out.index(dup)] = c
        return out

    # --- 2. 找漏 ---

    def find_missing(self, task: str, constraints: list[Constraint]) -> list[Constraint]:
        existing = "\n".join("- " + c.text for c in constraints)
        key = hashlib.sha1((task + "|" + existing).encode("utf-8")).hexdigest()
        if key in self._cache:
            return [replace(c) for c in self._cache[key]]
        if self.fast and self._missing_calls >= 1:
            return []
        self._missing_calls += 1
        raw = self.llm.complete(MISSING_PROMPT.format(task=task, existing=existing))
        out = self._parse(raw, source="missing")
        self._cache[key] = out
        return [replace(c) for c in out]

    def coverage(self, task: str, constraints: list[Constraint],
                 frame=None) -> float:
        if self.fast:
            return 1.0 if constraints else 0.0
        if frame is not None and not frame.is_goal:
            return 1.0
        return min(1.0, len(constraints) / 2.0)

    # --- 3. 默认偏置惩罚 ---

    def _is_default(self, c: Constraint) -> bool:
        return any(w in c.text for w in DEFAULT_WORDS)

    def apply_default_bias(self, c: Constraint) -> Constraint:
        """缺失项 ×1.5；默认假设至少 0.6 不确定。"""
        u = c.uncertainty
        if c.source == "missing":
            u *= self.missing_bias
        if self._is_default(c):
            u = max(u, 0.6)
        return replace(c, uncertainty=min(1.0, u))

    def _calibrate_question(self, c: Constraint) -> Constraint:
        """问题句的 impact 至少 0.7×uncertainty：高不确定通常意味着高潜在影响。"""
        if self._is_question(c.text):
            return replace(c, impact=max(
                c.impact, min(1.0, 0.7 * c.uncertainty)))
        return c

    # --- 4. 打分 + 聚类选根 ---

    def filter_and_cluster(self, candidates: list[Constraint]) -> list[Constraint]:
        scored = [self.apply_default_bias(c) for c in candidates]
        scored = [self._calibrate_question(c) for c in scored]
        kept = [c for c in scored
                if c.score >= self.tau and c.impact >= self.min_impact]

        groups: dict[str, list[Constraint]] = {}
        for c in kept:
            key = c.cluster or c.text
            groups.setdefault(key, []).append(c)

        roots: list[Constraint] = []
        for group in groups.values():
            questions = [c for c in group if self._is_question_constraint(c)]
            if questions:
                q_roots = [c for c in questions if c.is_root] or questions
                roots.append(max(q_roots, key=lambda c: c.score))
                continue
            cands = [c for c in group if c.is_root] or group
            roots.append(max(cands, key=lambda c: c.score))
        roots.sort(key=lambda c: (not self._is_question_constraint(c), -c.score))
        return roots

    @staticmethod
    def _is_question(text: str) -> bool:
        t = text.strip()
        if t.endswith(("？", "?")):
            return True
        return any(w in t for w in ["是否", "还是", "要不要", "请问",
                                    "该不该", "vs", "VS", "对比", "二选一"])

    @classmethod
    def _is_question_constraint(cls, c: Constraint) -> bool:
        return bool(c.options) or cls._is_question(c.text)

    # --- 解析 ---

    def _num(self, v, default: float = 0.5) -> float:
        if isinstance(v, (int, float)):
            return max(0.0, min(1.0, float(v)))
        s = str(v or "")
        if "高" in s:
            return 0.85
        if "中" in s:
            return 0.5
        if "低" in s:
            return 0.2
        m = re.search(r"(0?\.\d+|\d+)", s)
        if m:
            x = float(m.group(1))
            if x > 1:
                x /= 100.0
            return max(0.0, min(1.0, x))
        return default

    def _res(self, v, default: float = 0.5) -> float:
        if isinstance(v, (int, float)):
            return max(0.0, min(1.0, float(v)))
        s = str(v or "")
        if s.startswith("否") or "不能" in s or "无法" in s:
            return 0.1
        if "是" in s or "可" in s or "能" in s:
            return 0.9
        return self._num(v, default)

    def _parse(self, raw: str, source: str) -> list[Constraint]:
        start = raw.find("[")
        end = raw.rfind("]")
        if start < 0 or end < 0:
            return []
        try:
            data = json.loads(raw[start:end + 1])
        except Exception:
            return []
        out = []
        for d in data:
            if not isinstance(d, dict):
                continue
            try:
                text = (d.get("text") or d.get("constraint") or d.get("item")
                        or d.get("description"))
                options = []
                choice = d.get("choice")
                if isinstance(choice, dict):
                    if choice.get("question"):
                        text = choice["question"]
                    raw_opts = choice.get("options", [])
                else:
                    raw_opts = d.get("options", [])
                if isinstance(raw_opts, list):
                    options = [str(x) for x in raw_opts if str(x).strip()]
                if not text:
                    continue
                scope = str(d.get("scope", "environment")).lower()
                if scope not in ("environment", "rule", "universal"):
                    scope = "environment"
                owner = str(d.get("owner", "user")).lower()
                if owner not in ("user", "ai"):
                    owner = "user"
                kind = str(d.get("kind", "ambiguity")).lower()
                if kind not in ("parameter", "preference", "definition",
                                "principle", "policy", "ambiguity",
                                "style"):
                    kind = "ambiguity"
                out.append(Constraint(
                    text=str(text),
                    impact=self._num(d.get("impact")),
                    uncertainty=self._num(d.get("uncertainty")),
                    resolvable=self._res(d.get("resolvable")),
                    cluster=str(d.get("cluster", "")),
                    is_root=bool(d.get("is_root", False)),
                    source=source,
                    options=options,
                    scope=scope,
                    owner=owner,
                    kind=kind,
                    key=str(d.get("key", "")),
                    dimension=str(d.get("dimension", "")),
                ))
            except Exception:
                continue
        return out


# ============================================================
# 接进 EVOC
# ============================================================

UNDERSPECIFIED_CUES = ["最大", "最优", "怎么", "如何", "是否", "多少",
                       "该不该", "要不要", "看情况", "随便", "回测", "分镜",
                       "生成"]


def looks_underspecified(task: str) -> bool:
    return any(w in task for w in UNDERSPECIFIED_CUES)


class ConstraintPipeline:
    """把根约束变成 EVOC 的 assumptions / ask prompt / verify checklist。"""

    def __init__(self, extractor: ConstraintExtractor, engine: EVOCEngine):
        self.extractor = extractor
        self.engine = engine
        self.last_frame = None

    def prepare(self, task: str, replace: bool = True,
                num_samples: int = 1) -> list[Constraint]:
        if not should_analyze(task):
            return []
        frame = parse_goal(task)
        self.last_frame = frame
        first = self.extractor.extract(task, num_samples=num_samples)
        coverage = (self.extractor.coverage(task, first, frame)
                    if self.extractor.fast else 0.0)
        self.extractor.last_coverage = coverage
        if self.extractor.fast:
            missing = []
        else:
            missing = GapAnalyzer(self.extractor).analyze(task, first)
        from brain.coverage import ensure as ensure_coverage
        combined = ensure_coverage(task, frame, first + missing)
        roots = self.extractor.filter_and_cluster(combined)
        self.engine.state.query = task
        self.sync_assumptions(roots, replace=replace)
        return roots

    def sync_assumptions(self, roots: list[Constraint],
                         replace: bool = True) -> None:
        new = [
            Assumption(text=c.text, p_fail=c.uncertainty,
                       delta_u=(c.delta_u if c.delta_u is not None
                                else c.impact),
                       user_can_resolve=c.resolvable)
            for c in roots if c.delta_source != "unmeasured"
        ]
        if replace:
            self.engine.state.assumptions = new
        else:
            self.engine.state.assumptions.extend(new)

    @staticmethod
    def _to_question(text: str) -> str | None:
        """把“不考虑X / 默认X”的陈述改成二选一问题。"""
        t = text.strip()
        if "不考虑" in t:
            obj = t.split("不考虑", 1)[1].strip("，。； ")
            if obj:
                return "是否允许" + obj + "？"
        if "默认" in t:
            obj = t.split("默认", 1)[1].strip("，。； ")
            if obj:
                return "是否按默认「" + obj + "」处理？"
        return None

    @staticmethod
    def is_askable(c: Constraint) -> bool:
        if c.owner != "user" or c.scope not in ("environment", "rule"):
            return False
        if c.kind == "style":
            return False
        if c.kind == "preference" and any(
                w in c.text for w in ("解释深度", "深度", "篇幅", "格式",
                                      "语气", "风格", "案例", "举例",
                                      "详细", "简洁", "面向")):
            return False
        return True

    @staticmethod
    def select_for_ask(roots: list[Constraint], k: int = 2) -> list[Constraint]:
        askable = [c for c in roots if ConstraintPipeline.is_askable(c)]
        uniq: list[Constraint] = []
        for c in askable:
            if any(_similarity(c.text, u.text) >= 0.5 for u in uniq):
                continue
            uniq.append(c)
        # 参数/歧义优先；偏好次之；同层问题优先，再按分数
        priority = {"parameter": 0, "ambiguity": 0, "preference": 1,
                    "policy": 2, "definition": 3, "principle": 4,
                    "style": 9}
        uniq.sort(key=lambda c: (
            priority.get(c.kind, 9),
            0 if ConstraintExtractor._is_question_constraint(c) else 1,
            -c.score))
        return uniq[:k]

    @staticmethod
    def ask_prompt(roots: list[Constraint], k: int = 2) -> str:
        if not roots:
            return ""
        shown = ConstraintPipeline.select_for_ask(roots, k=k)
        if not shown:
            return ""
        lines = ["为了把答案做准，需要确认 %d 个关键点：" % len(shown)]
        for i, c in enumerate(shown, 1):
            if c.kind == "parameter" and not c.options:
                q = c.text.rstrip("？? ") + "（请填写）"
            elif c.options:
                base = c.text.rstrip("？? ")
                q = base + "（" + " / ".join(c.options) + "）"
            else:
                q = c.text
                rewritten = ConstraintPipeline._to_question(q)
                if rewritten:
                    q = rewritten
                elif not any(w in q for w in QUESTION_WORDS):
                    q = "请确认：" + q + " 是否成立？"
            # 去掉“；若…”式的反事实解释，避免把错误数字带进 ask
            q = re.split(r"[；;]若", q)[0].strip()
            if not q.endswith(("？", "?")):
                q += "？"
            lines.append("%d. %s" % (i, q))
        return "\n".join(lines)

    @staticmethod
    def checklist(roots: list[Constraint]) -> list[str]:
        return [c.text for c in roots]
