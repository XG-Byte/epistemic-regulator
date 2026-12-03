# -*- coding: utf-8 -*-
"""EVOC 引擎骨架：可代码化的部分。

不依赖外部库；模型调用用 Protocol/占位，便于替换。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, Sequence
import logging
import random

logger = logging.getLogger("evoc")


# ---------- 诊断驱动的动作偏好（2026-12-01） ----------
# 缺口类型是上层 DualStoreRetriever 算出来的，这里只认字符串值，
# 不 import brain.coverage —— 保持引擎不依赖 brain 包。
DIAG_MISSING_ASK_BOOST = 0.20        # 库里压根没有：逼着去问人
DIAG_STALE_ASK_PENALTY = 0.15        # 有但过期 / 没过门槛：别急着打扰用户
DIAG_EXPIRED_FIX_BOOST = 0.30        # × severity：没验证器时，越过期越值得深挖
DIAG_EXPIRED_TOOL_BOOST = 0.35       # × severity：有验证器时，重验证是正解
DIAG_EXPIRED_REASON_WITH_TOOL = 0.12 # 有验证器时，推理只做兜底，不许盖过修复
DIAG_FILTERED_RETRIEVE_BOOST = 0.25  # 放宽条件就能查到
DIAG_FILTERED_REASON_BOOST = 0.10    # 无检索图时的退路（仍是「再查一次」）

_ROUTE = {"missing": "ask", "expired": "reason", "filtered": "retrieve"}


def diagnosis_of(coverage) -> str:
    """从覆盖率账本里取缺口类型：none|missing|expired|filtered；没有账本返回 ""。"""
    if coverage is None:
        return ""
    kind = getattr(coverage, "diagnosis", None)
    if kind is None:
        return ""
    return str(getattr(kind, "value", kind)).lower()


def preferred_action(coverage, has_tool: bool = False) -> str:
    """该缺口类型最该走的动作（只用于解释与日志，不参与强行指派）。

    有验证器时，EXPIRED 的正解是 tool（去源头重验证）；
    没有验证器才退到 reason（只能推理）。
    """
    diag = diagnosis_of(coverage)
    if diag == "expired" and has_tool:
        return "tool"
    return _ROUTE.get(diag, "sample")


def format_diagnosis(coverage, has_tool: bool = False) -> str:
    """决策 trace：`[诊断] 缺口类型：EXPIRED -> 偏好动作：tool`"""
    diag = diagnosis_of(coverage)
    if not diag or diag == "none":
        return ""
    return "[诊断] 缺口类型：%s -> 偏好动作：%s" % (
        diag.upper(), preferred_action(coverage, has_tool))


def _share(gap_kinds, kind: str) -> float | None:
    """某一类缺口在 gap 里的占比；没有 per-need 信息时返回 None（退回旧行为）。"""
    if not gap_kinds:
        return None
    total = len(gap_kinds)
    if total <= 0:
        return None
    return sum(1 for v in gap_kinds.values() if v == kind) / total


def _ask_bias(diag: str, gap_kinds=None) -> float:
    """问人的收益 = 缺失占比 × 奖励 - 陈旧占比 × 惩罚。

    只看 diag 的旧实现：5 个 MISSING + 1 个 EXPIRED 会被判成 expired，
    于是整轮扣 0.15 —— 缺失再多也不问。按占比算就没有这个问题。
    """
    s_missing = _share(gap_kinds, "missing")
    if s_missing is not None:
        s_stale = sum(v for k, v in (("expired", _share(gap_kinds, "expired")),
                                     ("filtered", _share(gap_kinds, "filtered")))
                      if v is not None)
        return DIAG_MISSING_ASK_BOOST * s_missing - DIAG_STALE_ASK_PENALTY * s_stale
    if diag == "missing":
        return DIAG_MISSING_ASK_BOOST
    if diag in ("expired", "filtered"):
        return -DIAG_STALE_ASK_PENALTY
    return 0.0


def _reason_bias(diag: str, gap_kinds=None) -> float:
    s_filtered = _share(gap_kinds, "filtered")
    if s_filtered is not None:
        return DIAG_FILTERED_REASON_BOOST * s_filtered
    return DIAG_FILTERED_REASON_BOOST if diag == "filtered" else 0.0


# ---------- 配置 ----------

@dataclass
class Environment:
    role: str = "engineer"
    purpose: str = "solve"
    stakes: str = "medium"          # low|medium|high
    time: str = "normal"            # normal|urgent
    output: str = "single"          # single|branch|process|advice
    ambiguity: str = "ok"           # must|ok|any
    tau: float = 0.1                # 容差
    K: float = 2.0                  # 线性衰减尺度
    lambda_c: float = 1.0
    lambda_h: float = 2.0
    c_sample: float = 0.05
    c_reason: float = 0.10
    c_tool: float = 0.05
    max_samples: int = 16
    max_asks: int = 1
    max_reason: int = 4
    max_tool: int = 3
    max_retrieve: int = 2
    c_retrieve: float = 0.02
    retrieve_k: int = 5
    retrieve_effect: float = 0.5   # κ：检索把 p_fail 降掉的比例
    max_verify: int = 2
    c_verify: float = 0.05
    action_priors: dict[str, float] = field(default_factory=dict)


@dataclass
class Assumption:
    text: str
    p_fail: float = 0.5             # 假设不成立的概率
    delta_u: float = 0.0            # 不成立时 |ΔU|
    user_can_resolve: bool = False
    node_id: str | None = None       # 可选：认知图里的节点


@dataclass
class Boundary:
    """规则边界：硬规则、软规则、风险溢价。"""
    hard: list = field(default_factory=list)   # callable(str) -> bool（True=允许）
    soft: list = field(default_factory=list)   # callable(str) -> float（罚分）
    risk: float = 0.5

    def check(self, answer: str) -> tuple[bool, float]:
        for rule in self.hard:
            if not rule(answer):
                return False, float("inf")
        return True, sum(rule(answer) for rule in self.soft)


@dataclass
class VerifyResult:
    allowed: bool
    penalty: float
    evidence: str = ""
    ok: bool = True          # 验证本身是否成功执行


class Verifier(Protocol):
    def verify(self, answer: str) -> VerifyResult: ...


class RuleVerifier:
    """用 Boundary 做确定性检查，不调外部工具。"""

    def __init__(self, hard: list | None = None, soft: list | None = None):
        self.boundary = Boundary(hard=hard or [], soft=soft or [])

    def verify(self, answer: str) -> VerifyResult:
        allowed, penalty = self.boundary.check(answer)
        return VerifyResult(allowed, penalty, "rule")


class CallableVerifier:
    """把任意检查函数包装成 Verifier。

    函数返回 dict：{"allowed": bool, "penalty": float, "evidence": str}
    或直接返回 VerifyResult；异常时按“未验证”处理。
    """

    def __init__(self, fn):
        self.fn = fn

    def verify(self, answer: str) -> VerifyResult:
        try:
            r = self.fn(answer)
            if isinstance(r, VerifyResult):
                return r
            return VerifyResult(
                bool(r.get("allowed", True)),
                float(r.get("penalty", 0.0)),
                str(r.get("evidence", "callable")),
                True,
            )
        except Exception as e:
            return VerifyResult(True, 0.0, f"error:{e}", False)


@dataclass
class State:
    scores: list[float] = field(default_factory=list)   # 已采样的 U
    assumptions: list[Assumption] = field(default_factory=list)
    coverage: object | None = None   # CoverageResult：双库检索账本（可缺省）
    gap_kinds: dict = field(default_factory=dict)   # per-need 缺口类型：need -> expired/filtered/missing
    asked: int = 0
    reasons: int = 0
    tools: int = 0
    retrieves: int = 0
    retrieved: set[str] = field(default_factory=set)
    query: str = ""
    answer_text: str = ""
    verifies: int = 0
    verified: bool = False
    verification_failed: bool = False
    verification_penalty: float = 0.0
    verification_evidence: str = ""
    verify_targets: list = field(default_factory=list)   # [(need, ref, severity)]
    refreshed: list = field(default_factory=list)        # [(need, old_ref, new_ref)]
    spent_c: float = 0.0
    spent_h: int = 0
    answered: bool = False


# ---------- 模型接口（占位） ----------

class Solver(Protocol):
    def sample(self, k: int) -> list[float]:
        """返回 k 个候选的 U 分数（0-1）。"""


class AssumptionElicitor(Protocol):
    def elicit(self, task: str) -> list[Assumption]:
        """列假设，并给出 p_fail / delta_u / user_can_resolve 的估计。"""


class Answerer(Protocol):
    def answer(self, state: State, branch: bool) -> str:
        """根据状态给最终答案；branch=True 时可给条件回答。"""


class KnowledgeBase(Protocol):
    def lookup(self, query: str) -> list[str]:
        """查惯例/事实；返回命中的条目。"""


class DictKnowledge:
    def __init__(self, rules: dict[str, list[str]] | None = None):
        self.rules = rules or {}

    def lookup(self, query: str) -> list[str]:
        out = []
        for key, vals in self.rules.items():
            if key in query:
                out.extend(vals)
        return out


class Memory(Protocol):
    def get(self, key: str, default=None): ...
    def set(self, key: str, value) -> None: ...


class SessionMemory:
    def __init__(self):
        self.data: dict[str, object] = {}

    def get(self, key: str, default=None):
        return self.data.get(key, default)

    def set(self, key: str, value) -> None:
        self.data[key] = value


class Feedback(Protocol):
    def record(self, task: str, outcome: float) -> None: ...
    def summary(self) -> dict: ...


class InMemoryFeedback:
    def __init__(self):
        self.records: list[tuple[str, float]] = []

    def record(self, task: str, outcome: float) -> None:
        self.records.append((task, outcome))

    def summary(self) -> dict:
        if not self.records:
            return {"n": 0, "mean": 0.0}
        vals = [o for _, o in self.records]
        return {"n": len(vals), "mean": sum(vals) / len(vals)}


class RetrievalCalibrator:
    """学习 κ：检索实际把 p_fail 降掉的比例。"""

    def __init__(self, kappa: float = 0.5):
        self.kappa = kappa
        self.n = 0

    def observe(self, before: float, after: float) -> None:
        if before <= 1e-9:
            return
        # 用变化幅度衡量“检索是否真的解决了不确定性”，不区分方向
        obs = max(0.0, min(1.0, abs(before - after) / before))
        self.n += 1
        self.kappa += (obs - self.kappa) / self.n


# ---------- 动作 ----------

@dataclass(frozen=True)
class Action:
    kind: str                        # sample|reason|tool|ask|stop
    k: int = 0


# ---------- 引擎 ----------

def _beta_params(scores: Sequence[float]) -> tuple[float, float]:
    """弱先验 + 矩估计，避免单样本退化。"""
    a0 = b0 = 2.0
    n = len(scores)
    m = (sum(scores) + a0) / (n + a0 + b0)
    if n >= 2:
        mu = sum(scores) / n
        var = sum((x - mu) ** 2 for x in scores) / (n - 1)
    else:
        var = 0.05
    var = max(var, 0.01)
    k = m * (1 - m) / var - 1
    k = max(k, 1.0)
    return max(m * k, 0.5), max((1 - m) * k, 0.5)


def _fit_mixture(scores: Sequence[float]) -> tuple[float, float, float]:
    """点质量在 1.0 + 其余用 Beta。返回 (p, a, b)。"""
    n = len(scores)
    ones = sum(1 for x in scores if x >= 1.0 - 1e-9)
    p = ones / n if n else 0.0
    low = [x for x in scores if x < 1.0 - 1e-9]
    a, b = _beta_params(low if low else [0.5])
    return p, a, b


def expected_max(scores: Sequence[float], total_k: int, draws: int = 200) -> float:
    """点质量 + Beta 混合下的 best-of-k 期望最高分。"""
    if not scores:
        scores = [0.5]
    p, a, b = _fit_mixture(scores)
    if total_k <= 1:
        return p * 1.0 + (1 - p) * (a / (a + b))
    best_sum = 0.0
    for _ in range(draws):
        m = 0.0
        for _ in range(total_k):
            v = 1.0 if random.random() < p else random.betavariate(a, b)
            if v > m:
                m = v
        best_sum += m
    return best_sum / draws


class EVOCEngine:
    def __init__(self, env: Environment, solver: Solver,
                 elicitor: AssumptionElicitor | None = None,
                 answerer: Answerer | None = None,
                 knowledge: KnowledgeBase | None = None,
                 memory: Memory | None = None,
                 feedback: Feedback | None = None,
                 graph=None,
                 graph_feedback=None,
                 retrieval_calibrator=None,
                 boundary=None,
                 verifier=None,
                 knowledge_verifier=None):
        self.env = env
        self.solver = solver
        self.elicitor = elicitor
        self.answerer = answerer
        self.knowledge = knowledge
        self.memory = memory
        self.feedback = feedback
        self.graph = graph
        self.graph_feedback = graph_feedback
        self.retrieval_calibrator = retrieval_calibrator
        self.boundary = boundary
        self.verifier = verifier
        self.knowledge_verifier = knowledge_verifier   # 过期知识的重验证器
        self.state = State()
        self._last_diag = None

    # --- 图 → 估计 ---

    def _graph_p_fail(self, node_id: str, base: float) -> float:
        sup = sum(e.weight for e in self.graph.edges
                  if e.dst == node_id and e.kind == "supports"
                  and e.src in self.state.retrieved)
        con = sum(e.weight for e in self.graph.edges
                  if e.dst == node_id and e.kind == "contradicts"
                  and e.src in self.state.retrieved)
        return max(0.0, min(1.0, base * (1 + con) / (1 + sup)))

    def _graph_delta_u(self, node_id: str, base: float) -> float:
        scores = [n.meta["score"] for n in self.graph.neighbors(node_id, kind="derived_from")
                  if "score" in n.meta]
        if len(scores) >= 2:
            return max(scores) - min(scores)
        return base

    def _retrieve_potential(self) -> float:
        if self.graph is None:
            return 0.0
        gain = 0.0
        for x in self.state.assumptions:
            if not x.node_id:
                continue
            potential = [e for e in self.graph.edges
                         if e.dst == x.node_id and e.kind in ("supports", "contradicts")
                         and e.src not in self.state.retrieved]
            if potential:
                gain += x.p_fail * x.delta_u
        return gain

    # --- EVOC ---

    def set_coverage(self, coverage, gap_kinds=None) -> None:
        """注入双库检索账本；缺省 None 时全部退回旧行为。

        gap_kinds 是 per-need 的缺口类型（need -> expired/filtered/missing）。
        只看 diagnosis 会把多个 need 压成一个标签：5 个 MISSING + 1 个 EXPIRED
        会被按 EXPIRED 定价，于是「问人」被扣分 —— 那正是把类型又压回标量。
        """
        self.state.coverage = coverage
        self.state.gap_kinds = dict(gap_kinds or {})

    def set_verification_targets(self, targets) -> None:
        """注入待重验证的条目：[(need, expired_ref, severity), ...]"""
        self.state.verify_targets = list(targets or ())

    def _verify_targets(self) -> list:
        return list(getattr(self.state, "verify_targets", ()) or ())

    def _has_verifier(self) -> bool:
        return getattr(self, "knowledge_verifier", None) is not None

    def evoc(self, a: Action) -> float:
        base = self._evoc_base(a)
        if base == float("-inf"):
            return base
        return base + self.env.action_priors.get(a.kind, 0.0)

    def _evoc_base(self, a: Action) -> float:
        e = self.env
        s = self.state
        cov = getattr(s, "coverage", None)
        diag = diagnosis_of(cov)
        covered = cov is not None and bool(getattr(cov, "is_complete", False))
        empty = cov is not None and bool(getattr(cov, "is_empty", False))
        severity = (float(getattr(cov, "severity", 0.0) or 0.0)
                    if cov is not None else 0.0)
        # 「零命中」不再等于「什么都没有」：EXPIRED / FILTERED 时东西是有的，
        # 只是过期了或没过门槛，所以推理与重查仍然有意义。
        no_evidence = empty and diag in ("", "none", "missing")
        if a.kind == "sample":
            if cov is not None and empty:
                # 没有任何**有效**命中（过期的、没过门槛的都算没有依据）
                return float("-inf")
            cur = max(s.scores) if s.scores else 0.0
            n_cur = len(s.scores)
            n_new = min(a.k, e.max_samples - n_cur)
            if n_new <= 0:
                return float("-inf")
            gain = expected_max(s.scores, n_cur + n_new) - cur
            return gain - e.lambda_c * n_new * e.c_sample
        if a.kind == "ask":
            if s.asked >= e.max_asks:
                return float("-inf")
            if covered:
                # 双库已覆盖全部未知项：没有可问的，问就是浪费用户的注意力
                return float("-inf")
            if len(s.scores) < 1 and not no_evidence:
                return float("-inf")  # 有证据但还没采样：先采样
            gain = 0.0
            for x in s.assumptions:
                if not x.user_can_resolve:
                    continue
                p_fail, delta_u = x.p_fail, x.delta_u
                if self.graph is not None and x.node_id:
                    p_fail = self._graph_p_fail(x.node_id, p_fail)
                    delta_u = self._graph_delta_u(x.node_id, delta_u)
                factor = 1.0
                if self.knowledge is not None and self.knowledge.lookup(x.text):
                    factor = 0.5  # 有惯例可依，不确定性减半
                gain += p_fail * delta_u * factor
            return (gain - e.lambda_h
                    + _ask_bias(diag, getattr(s, 'gap_kinds', None)))
        if a.kind == "reason":
            if s.reasons >= e.max_reason:
                return float("-inf")
            if cov is not None:
                if diag == "missing":
                    # 库里压根没有：推得再深也是无中生有
                    return float("-inf")
                if no_evidence:
                    return float("-inf")
                if covered:
                    return float("-inf")  # 已全覆盖，再推就是重复劳动
                gap_n = len(getattr(cov, "gap", ()) or ())
                # 一个缺口不值得单独推一轮；两个以上开始值钱，按缺口数线性加价
                base = 0.05 + 0.05 * min(gap_n, 6)
            else:
                base = 0.05
            gain = base / (1 + s.reasons)  # 递减
            if diag == "expired":
                # 有验证器时推理只是兜底，不许盖过真正的修复动作
                boost = (DIAG_EXPIRED_REASON_WITH_TOOL if self._has_verifier()
                         else DIAG_EXPIRED_FIX_BOOST) * severity
            else:
                boost = 0.0
            return (gain - e.lambda_c * e.c_reason
                    + boost
                    + _reason_bias(diag, getattr(s, 'gap_kinds', None)))
        if a.kind == "tool":
            if s.tools >= e.max_tool:
                return float("-inf")
            if diag == "expired" and self._has_verifier() \
                    and not self._verify_targets():
                return float("-inf")  # 没有待验证的条目，工具就是空转
            gain = 0.03 / (1 + s.tools)  # 递减
            boost = 0.0
            if diag == "expired" and self._has_verifier():
                _mix = getattr(s, "gap_kinds", None)
                _s_exp = _share(_mix, "expired")
                boost = (DIAG_EXPIRED_TOOL_BOOST * severity
                         * (_s_exp if _s_exp is not None else 1.0))
            return gain - e.lambda_c * e.c_tool + boost
        if a.kind == "retrieve":
            if self.graph is None or s.retrieves >= e.max_retrieve:
                return float("-inf")
            if diag in ("missing", "expired"):
                return float("-inf")  # 没有可挖的 / 过期要靠重新验证，不是再搜
            if no_evidence or covered:
                return float("-inf")  # 没依据可挖 / 已经挖够了
            kappa = (self.retrieval_calibrator.kappa
                     if self.retrieval_calibrator is not None
                     else e.retrieve_effect)
            return (kappa * self._retrieve_potential()
                    - e.lambda_c * e.c_retrieve
                    + (DIAG_FILTERED_RETRIEVE_BOOST
                       if diag == "filtered" else 0.0))
        if a.kind == "verify":
            if (self.boundary is None or s.verifies >= e.max_verify
                    or s.verified or not s.answer_text):
                return float("-inf")
            allowed, penalty = self.boundary.check(s.answer_text)
            if allowed and penalty <= 0:
                return -e.lambda_c * e.c_verify
            return min(1.0, penalty) - e.lambda_c * e.c_verify
        return 0.0

    # --- 循环 ---

    def candidates(self) -> list[Action]:
        acts = [Action("stop")]
        cov = getattr(self.state, "coverage", None)
        diag = diagnosis_of(cov)
        no_evidence = (cov is not None
                       and bool(getattr(cov, "is_empty", False))
                       and diag in ("", "none", "missing"))
        if len(self.state.scores) < self.env.max_samples:
            acts.append(Action("sample", k=3))
        if self.state.reasons < self.env.max_reason:
            acts.append(Action("reason"))
        if self.state.tools < self.env.max_tool:
            acts.append(Action("tool"))
        if (self.state.assumptions and self.state.asked < self.env.max_asks
                and (len(self.state.scores) >= 1 or no_evidence)):
            acts.append(Action("ask"))
        if self.graph is not None and self.state.retrieves < self.env.max_retrieve:
            acts.append(Action("retrieve", k=self.env.retrieve_k))
        if (self.boundary is not None and not self.state.verified
                and self.state.verifies < self.env.max_verify
                and self.state.answer_text):
            acts.append(Action("verify"))
        return acts

    def _run_knowledge_tool(self) -> float:
        """执行 tool：拿最严重的过期条目去外部重验证，并把结果落库。

        返回实际花费（没有验证器时退回 env.c_tool 的通用工具价）。
        """
        verifier = getattr(self, "knowledge_verifier", None)
        targets = self._verify_targets()
        if verifier is None or not targets:
            return self.env.c_tool
        need, ref, _sev = max(targets, key=lambda t: (
            t[2] if len(t) > 2 else 0.0))
        self.state.verify_targets = [t for t in targets
                                     if not (t[0] == need and t[1] == ref)]
        try:
            result = verifier.verify(need, ref)
        except Exception as exc:            # 外部源挂了不该炸掉整轮决策
            logger.warning("[Tool] 验证失败：%s", exc)
            return self.env.c_tool
        cost = float(getattr(result, "cost", 0.0) or 0.0)
        if getattr(result, "is_updated", False):
            logger.info("[Tool] 验证成功，旧版本已废弃，新版本已入库，消耗 %.2f",
                        cost)
            self.state.refreshed.append((need, ref, result.new_ref))
        else:
            note = getattr(result, "note", "") or "外部源无更新"
            logger.info("[Tool] 未更新：%s（消耗 %.2f）", note, cost)
        return cost

    def step(self) -> Action:
        cov = getattr(self.state, "coverage", None)
        line = format_diagnosis(cov, has_tool=self._has_verifier())
        if line and line != self._last_diag:
            logger.info(line)
            self._last_diag = line
        acts = self.candidates()
        evs = {a: self.evoc(a) for a in acts}
        best = max(evs, key=evs.get)
        if evs[best] <= 0:
            return Action("stop")
        self.execute(best)
        return best

    def execute(self, a: Action) -> None:
        s = self.state
        if a.kind == "sample":
            n = min(a.k, self.env.max_samples - len(s.scores))
            if n <= 0:
                return
            s.scores.extend(self.solver.sample(n))
            s.spent_c += n * self.env.c_sample
        elif a.kind == "ask":
            s.asked += 1
            s.spent_h += 1
        elif a.kind == "reason":
            s.reasons += 1
            s.spent_c += self.env.c_reason
        elif a.kind == "tool":
            s.tools += 1
            s.spent_c += self._run_knowledge_tool()
        elif a.kind == "retrieve":
            before = {x.node_id: self._graph_p_fail(x.node_id, x.p_fail)
                      for x in s.assumptions if x.node_id}
            nodes = self.graph.retrieve(self.state.query, a.k)
            for n in nodes:
                s.retrieved.add(n.id)
            s.retrieves += 1
            s.spent_c += self.env.c_retrieve
            if self.retrieval_calibrator is not None:
                for x in s.assumptions:
                    if not x.node_id or x.node_id not in before:
                        continue
                    after = self._graph_p_fail(x.node_id, x.p_fail)
                    self.retrieval_calibrator.observe(before[x.node_id], after)
        elif a.kind == "verify":
            s.verifies += 1
            s.verified = True
            s.spent_c += self.env.c_verify
            if self.verifier is not None:
                r = self.verifier.verify(s.answer_text)
                s.verification_failed = not r.allowed
                s.verification_penalty = r.penalty
                s.verification_evidence = r.evidence

    def run(self) -> str:
        if self.elicitor is not None and not self.state.assumptions:
            self.state.assumptions = self.elicitor.elicit("task")
        if not self.state.scores:
            self.state.scores.extend(self.solver.sample(1))  # 基线采样
        for _ in range(50):
            a = self.step()
            if a.kind == "stop":
                break
            if (not getattr(self, "cost_escalated", False)
                    and getattr(self.solver, "calls", 0) >= 2):
                self.env.lambda_c *= 2.0
                self.cost_escalated = True
        best = max(self.state.scores) if self.state.scores else 0.0
        if self.memory is not None:
            self.memory.set("last_best_score", best)
        if self.feedback is not None:
            self.feedback.record("task", best)
        if self.graph_feedback is not None:
            ids = [x.node_id for x in self.state.assumptions if x.node_id]
            self.graph_feedback.record(best, assumption_ids=ids)
        branch = self.env.output == "branch"
        if self.answerer is not None:
            return self.answerer.answer(self.state, branch)
        return "answer"


def rationalization_check(before, after, explanation: str = "") -> bool:
    """解释前后决策是否改变；改变则可能是事后合理化。"""
    return before != after


# ---------- 一个 mock 示例（不跑测试，仅展示接口） ----------

class MockSolver:
    def sample(self, k: int) -> list[float]:
        return [min(1.0, max(0.0, random.gauss(0.5, 0.25))) for _ in range(k)]


if __name__ == "__main__":
    env = Environment(output="branch")
    eng = EVOCEngine(env, MockSolver())
    print(eng.run())

