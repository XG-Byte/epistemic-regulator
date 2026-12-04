# -*- coding: utf-8 -*-
"""外置大脑门面：记忆 → 约束 → 决策 → 输出。"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from constraint_extractor import (Constraint, ConstraintExtractor,
                                  ConstraintPipeline)
from evoc_engine import Action, Environment, EVOCEngine, format_diagnosis

from .assumptions import audit_answer, high_impact_assumptions
from .assumptions import AssumptionLedger
from .consequence import ConsequenceLedger
from .coverage import GapKind
from .distiller import FeedbackDistiller
from .dualstore import KnowledgeStore, MemoryStore
from .frame_critic import critique_goal
from .goal_frame import parse_goal
from .instantiator import OptionInstantiator
from .knowledge import KnowledgeBase
from .lab_policy import load_priors
from .llm import LLMAnswerer, LLMSolver
from .memory import Memory
from .metacognition import MetaCognition
from .retrieval import DualStoreRetriever, Need
from .sensitivity_producer import GenericSensitivityProducer
from .store import Store
from .verify import KnowledgeRefresher, MockExternalVerifier


class MockSolver:
    def sample(self, k: int) -> list[float]:
        return [0.5] * k


class CannedAnswerer:
    def __init__(self, text: str = "（演示答案：请接入真实 solver/answerer）"):
        self.text = text

    def answer(self, state, branch: bool) -> str:
        return self.text


@dataclass
class BrainOutput:
    kind: str                       # ask | answer | reframe
    text: str
    roots: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    cost: float = 0.0
    choices: list[dict] = field(default_factory=list)
    reframe: dict | None = None


def _constraint_key(c) -> str:
    return c.key or c.dimension or c.text


class ExternalBrain:
    """本地持久 + 决策门面；会话只是调用方。"""

    def __init__(self, db_path: str = ":memory:", env: Environment | None = None,
                 solver=None, answerer=None, extractor=None,
                 extract_samples: int = 1,
                 memory=None, knowledge=None, metacognition=None,
                 solver_factory=None, answerer_factory=None,
                 sensitivity_producer=None, instantiator=None,
                 distiller=None,
                 knowledge_store=None, memory_store=None,
                 knowledge_db: str = ":memory:",
                 memory_db: str = ":memory:",
                 retriever: DualStoreRetriever | None = None,
                 assume_stores_provisioned: bool | None = None,
                 verifier=None,
                 consequence_db: str = ":memory:"):
        self.store = Store(db_path)
        self.memory = memory or Memory(self.store)
        self.kb = knowledge or KnowledgeBase(self.store)
        # 双库物理隔离：知识库与记忆库各自独立的 SQLite 连接
        # 两个 Store 都定义了 __len__：空库是 falsy，不能用 `or` 兜底，
        # 否则传进来的空库会被悄悄换成另一个空库，写入直接丢。
        self.knowledge_store = (knowledge_store if knowledge_store is not None
                                else KnowledgeStore(knowledge_db))
        self.memory_store = (memory_store if memory_store is not None
                             else MemoryStore(memory_db))
        self.retriever = (retriever if retriever is not None
                          else DualStoreRetriever(
                              self.knowledge_store, self.memory_store))
        self.assume_stores_provisioned = assume_stores_provisioned
        # 过期知识的重验证器：外部查证 + 旧版本废弃 + 新版本入库
        self.verifier = (verifier if verifier is not None
                         else KnowledgeRefresher(
                             MockExternalVerifier(delay=0.0),
                             self.knowledge_store))
        self.last_coverage = None
        self.last_bundle = None
        self.consequence = ConsequenceLedger(consequence_db)   # 答案 -> 凭据 的依赖账本
        # 让重验证路径自动回灌后果账本：否则「来源可靠性」永远看不到 invalidate，
        # 灰度观测会一直是满分（看起来像没问题，其实是没接线）。
        if hasattr(self.verifier, "ledger") and getattr(self.verifier, "ledger", None) is None:
            self.verifier.ledger = self.consequence
        self.last_reopened: list[int] = []       # 本轮被翻出来的失效答案
        self.assumption_ledger = AssumptionLedger()  # 答案 -> 假设（只记录，不判断失效）

        self.last_diagnosis = ""
        self.meta = metacognition or MetaCognition(self.store)
        self.sensitivity_producer = (sensitivity_producer
                                     or GenericSensitivityProducer())
        self.env = env or Environment(max_asks=1, lambda_h=0.4, max_samples=2)
        self.env.action_priors = load_priors(self.store)
        base_solver = solver or MockSolver()
        base_answerer = answerer or CannedAnswerer()
        llm = getattr(base_solver, "llm", None)
        self.instantiator = instantiator or OptionInstantiator(llm)
        self.distiller = distiller or FeedbackDistiller(self.memory, llm)

        if solver_factory is not None:
            self._solver_factory = solver_factory
        elif isinstance(base_solver, LLMSolver):
            self._solver_factory = lambda: LLMSolver(
                base_solver.llm, judge=base_solver.judge,
                fast=base_solver.fast)
        else:
            self._solver_factory = lambda: base_solver

        if answerer_factory is not None:
            self._answerer_factory = answerer_factory
        elif isinstance(base_answerer, LLMAnswerer):
            self._answerer_factory = lambda s: LLMAnswerer(s)
        else:
            self._answerer_factory = lambda s: base_answerer

        self.engine = EVOCEngine(
            self.env, base_solver, answerer=base_answerer,
            knowledge_verifier=self.verifier)
        # 默认 MockLLM 只认篱笆题；真实任务请注入带 LLM 的 extractor
        self.extractor = extractor or ConstraintExtractor()
        self.extract_samples = extract_samples
        self.pipeline = ConstraintPipeline(self.extractor, self.engine)
        self.last_roots = []

    def _new_runtime(self, action_priors: dict | None):
        env = replace(self.env)
        env.action_priors = dict(self.env.action_priors)
        if action_priors is not None:
            env.action_priors = dict(action_priors)
        solver = self._solver_factory()
        answerer = self._answerer_factory(solver)
        engine = EVOCEngine(env, solver, answerer=answerer,
                            knowledge_verifier=self.verifier)
        pipeline = ConstraintPipeline(self.extractor, engine)
        return env, engine, pipeline

    def think(self, task: str, action_priors: dict | None = None,
              dry_run: bool = False, task_id: str | None = None) -> BrainOutput:
        env, engine, pipeline = self._new_runtime(action_priors)
        self.engine = engine
        self.pipeline = pipeline
        return self._think(task, env, engine, pipeline, dry_run,
                           task_id or "")

    def _record_dependencies(self, task: str, text: str, assumptions=None) -> int:
        """登记「这个答案用了哪些凭据、依赖哪些假设」。返回 answer_id（0 表示未登记）。"""
        bundle = self.last_bundle
        aid = 0
        if bundle is not None and bundle.hits:
            refs, needs = [], []
            for hit in bundle.hits:
                item = hit.item
                ref = getattr(item, "ref", "") or getattr(item, "key", "")
                for need in (hit.needs or ()):
                    refs.append(str(ref))
                    needs.append(str(need))
            if refs:
                aid = self.consequence.record(task, text, refs, needs)
        # 假设照记，即使没有命中凭据 —— 它本身就是「我当时默认了什么」
        self.assumption_ledger.record(aid, assumptions)
        return aid

    def _think(self, task: str, env: Environment, engine: EVOCEngine,
               pipeline: ConstraintPipeline, dry_run: bool = False,
               task_id: str = "") -> BrainOutput:
        frame = parse_goal(task)
        critique = critique_goal(frame)
        if critique.triggered:
            text = ("这个问题按原样不成立：%s。\n\n"
                    "可行的替代框架：\n- %s\n\n"
                    "先选目标，再谈方案。"
                    % (critique.reason,
                       "\n- ".join(critique.alternatives)))
            if not dry_run:
                round_no = (self.store.increment_task_round(task_id)
                            if task_id else 0)
                if task_id:
                    self.store.set_task_status(task_id, "reframed")
                self.store.add_trace(
                    task, task_id=task_id, rules=[], evidence=[],
                    cost=0.0, outcome="reframe", kind="reframe",
                    meta={"reframe": critique.to_dict(),
                          "reframe_no_alternative":
                              not critique.has_quantitative_alternative,
                          "round": round_no})
            return BrainOutput("reframe", text,
                               reframe=critique.to_dict())
        evidence = self.memory.search(task, k=5)
        round_no = 0
        if task_id and not dry_run:
            round_no = self.store.increment_task_round(task_id)

        frozen_payloads = (self.store.task_frozen_constraints(task_id)
                           if round_no > 1 else [])
        if frozen_payloads:
            roots = [Constraint.from_dict(p) for p in frozen_payloads]
            pipeline.last_frame = parse_goal(task)
            pipeline.engine.state.query = task
        else:
            roots = pipeline.prepare(task, replace=False,
                                     num_samples=self.extract_samples)

        known_values = {}
        if task_id and not dry_run:
            known_values = self.store.task_unknown_values(task_id)
        report = self.sensitivity_producer.produce(
            task, pipeline.last_frame, roots,
            resolved_values=known_values)
        roots = report.constraints
        default_assumptions = report.assumptions or {}
        active_total = (len(frozen_payloads) if frozen_payloads
                        else len(roots))
        if task_id and not dry_run and round_no == 1:
            self.store.freeze_task_constraints(task_id, roots, 1)

        resolved_keys = set()
        no_gain = False
        answer_impact = None
        answer_impact_from = []
        if task_id and not dry_run:
            rows = {r["unknown_key"]: r
                    for r in self.store.task_unknowns(task_id)}
            known = set(rows)
            resolved_keys = set(known)
            answer_impact_from = [
                k for k, r in rows.items()
                if r.get("source") == "user"
                and r.get("round") == round_no - 1]
            for key in known:
                after = (report.deltas or {}).get(key)
                if after is not None:
                    row = rows[key]
                    self.store.set_task_unknown(
                        task_id, key, row.get("value") or "",
                        row.get("source") or "user",
                        row.get("round") or round_no, delta_after=after,
                        answer_impact=(report.key_impacts or {}).get(key))
            if report.base_outcome is not None:
                old = self.store.task_last_conclusion(task_id)
                if old is not None:
                    denom = max(abs(old), report.conclusion_scale, 1e-6)
                    answer_impact = abs(
                        report.base_outcome - old) / denom
                    no_gain = answer_impact < 0.02
                self.store.set_task_conclusion(
                    task_id, report.base_outcome)
            roots = [c for c in roots if _constraint_key(c) not in known]
        unmeasured_texts = [c.text for c in roots
                            if c.delta_source in ("unmeasured", "failed")]
        roots = [c for c in roots
                 if c.delta_source not in ("unmeasured", "failed")]
        report.measured = sum(1 for c in roots
                              if c.delta_source == "measured")
        report.fallback = sum(1 for c in roots
                              if c.delta_source == "impact_fallback")
        report.unmeasured = sum(
            1 for c in report.constraints
            if c.delta_source == "unmeasured")
        report.failed = sum(
            1 for c in report.constraints if c.delta_source == "failed")
        pipeline.sync_assumptions(roots, replace=True)
        self.last_roots = list(roots)
        force_answer = round_no > 10
        assumptions = high_impact_assumptions(roots)

        # --- 双库检索：先算账，再决定花不花钱 ---
        needs = Need.from_constraints(roots)
        bundle = self.retriever.retrieve(needs)
        self.last_bundle = bundle
        self.last_coverage = bundle.coverage
        # 后果传播：这些 need 以前答过、而所依赖的知识已经被改写 -> 翻出来
        self.last_reopened = [a.answer_id for a in
                              self.consequence.stale([n.key for n in bundle.needs])]
        self.last_diagnosis = format_diagnosis(
            bundle.coverage, has_tool=self.verifier is not None)
        if self.last_diagnosis:
            # 决策 trace：缺口类型 → 偏好动作（也进 trace meta，便于事后复盘）
            self.store.log("evoc.diagnosis", {
                "line": self.last_diagnosis,
                "coverage": bundle.coverage.as_dict(),
                "gap_kinds": bundle.diagnostics.get("gap_kinds", {})})
        # 过期条目交给 EVOC 的 tool 去外部重验证
        engine.set_verification_targets(
            [(e["need"], e["ref"], e.get("severity", 0.0))
             for e in bundle.candidate_but_filtered
             if e.get("reason") == "expired"])
        gate_active = (bundle.provisioned
                       if self.assume_stores_provisioned is None
                       else bool(self.assume_stores_provisioned))
        # 只有双库真正部署过，才让覆盖率参与决策；空库不等于「缺知识」，
        # 否则全新安装的 brain 会对每个任务都先问一句。
        if gate_active:
            engine.set_coverage(bundle.coverage,
                               bundle.diagnostics.get("gap_kinds"))
        # 两库零命中 → 直接问，不跑采样/推理（推理没有依据，纯烧钱）。
        # 但只有「真的没有」才这样；过期 / 没过门槛说明东西是有的，
        # 该让 EVOC 走 tool / reason / retrieve 去修，而不是回头问人。
        force_ask = (gate_active and bundle.coverage.is_empty and bool(roots)
                     and bundle.coverage.diagnosis in (GapKind.MISSING,
                                                       GapKind.NONE))
        stale_pending = bundle.coverage.diagnosis in (GapKind.EXPIRED,
                                                      GapKind.FILTERED)

        engine.state.scores = [0.5]
        old = env.max_asks
        env.max_asks = 0 if force_answer else max(0, env.max_asks)
        ask_evoc = engine.evoc(Action("ask"))
        env.max_asks = old

        delta_meta = [
            {"key": _constraint_key(c),
             "delta": c.delta_u if c.delta_u is not None else c.impact,
             "source": c.delta_source}
            for c in roots
        ]
        if (roots and (ask_evoc > 0 or force_ask) and not force_answer
                and not stale_pending):
            k = 2
            ask_roots = pipeline.select_for_ask(roots, k=k)
        else:
            ask_roots = []
        if force_ask and not ask_roots:
            # 零命中，又没有可问的问题：允许作答，但禁止空转推理
            env.max_reason = 0
            env.max_retrieve = 0
        if ask_roots:
            text = pipeline.ask_prompt(roots, k=k)
            if not dry_run:
                self.memory.remember_episode(task, text, 0.0,
                                             {"kind": "ask", "domain": "task"})
                for rank, c in enumerate(ask_roots, 1):
                    if task_id:
                        before = (c.delta_u if c.delta_u is not None
                                  else c.impact)
                        self.store.set_task_unknown(
                            task_id, _constraint_key(c), "", "asked",
                            round_no, delta_before=before,
                            rank_before=rank)
                self.store.log("think.ask",
                               {"roots": [c.text for c in ask_roots]})
                self.store.add_trace(
                    task, task_id=task_id,
                    rules=[c.text for c in ask_roots],
                    evidence=[e.get("id") for e in evidence],
                    cost=0.0, outcome="ask", kind="ask",
                    meta={"round": round_no, "ask_evoc": ask_evoc,
                          "coverage": bundle.coverage.as_dict(),
                          "diagnosis": self.last_diagnosis,
                          "candidate_but_filtered":
                              bundle.candidate_but_filtered,
                          "force_ask": force_ask,
                          "decision": "ask", "sensitivity": delta_meta,
                          "measured": report.measured,
                          "fallback": report.fallback,
                          "failed": report.failed,
                          "skipped": report.skipped,
                          "unmeasured": unmeasured_texts,
                          "resolved": [{"key": k, "delta": 0.0}
                                       for k in sorted(resolved_keys)],
                          "no_gain": no_gain,
                          "answer_impact": answer_impact,
                          "answer_impact_from": answer_impact_from,
                          "conclusion_scale": report.conclusion_scale,
                          "base_outcome": report.base_outcome,
                          "assumed": default_assumptions,
                          "active_total": active_total,
                          "resolved_total": len(resolved_keys),
                          "question": text})
            choices = [{"question": c.text, "options": c.options}
                       for c in ask_roots]
            return BrainOutput("ask", text, [c.text for c in ask_roots],
                               [e["text"] for e in evidence], 0.0,
                               choices=choices)

        solver = engine.solver
        if hasattr(solver, "records"):
            solver.records.clear()
        if hasattr(solver, "task"):
            solver.task = task
        if hasattr(solver, "context"):
            context = ([e["text"] for e in evidence]
                       + [c.text for c in roots])
            if assumptions:
                context.append(
                    "必须在答案中显式声明这些高影响假设，并说明若不同结果如何变化："
                    + "；".join(c.text for c in assumptions))
            if unmeasured_texts:
                context.append(
                    "以下量未能评估，必须在答案中声明，不要当作已确认："
                    + "；".join(unmeasured_texts))
            if default_assumptions:
                context.append(
                    "以下为未确认默认值，必须在答案中声明为假设："
                    + "；".join("%s=%s" % (k, v)
                               for k, v in default_assumptions.items()))
            solver.context = context
        if not getattr(solver, "records", None):
            engine.state.scores = []
        answer = engine.run()
        text = str(answer)
        undeclared = audit_answer(text, assumptions)
        if unmeasured_texts:
            text += ("\n\n未能评估的量：\n- "
                     + "\n- ".join(unmeasured_texts))
        if default_assumptions:
            text += ("\n\n未确认默认值（可替换）：\n- "
                     + "\n- ".join("%s=%s" % (k, v)
                                  for k, v in default_assumptions.items()))
        if not dry_run:
            if undeclared:
                self.store.log("assumption.undeclared",
                               {"texts": undeclared}, level="warning")
            self.memory.remember_episode(task, text, 0.5,
                                         {"kind": "answer",
                                          "domain": "task"})
            self.store.log("think.answer",
                           {"cost": engine.state.spent_c})
            if task_id:
                self.store.set_task_status(task_id, "answered")
            self.store.add_trace(
                task, task_id=task_id,
                rules=[c.text for c in roots],
                evidence=[e.get("id") for e in evidence],
                cost=engine.state.spent_c, outcome="answer", kind="answer",
                meta={"undeclared": undeclared, "round": round_no,
                      "round_cap_hit": force_answer,
                      "sensitivity": delta_meta,
                      "measured": report.measured,
                      "fallback": report.fallback,
                      "failed": report.failed,
                      "skipped": report.skipped,
                      "unmeasured": unmeasured_texts,
                      "resolved": [{"key": k, "delta": 0.0}
                                   for k in sorted(resolved_keys)],
                      "no_gain": no_gain,
                      "answer_impact": answer_impact,
                      "answer_impact_from": answer_impact_from,
                      "conclusion_scale": report.conclusion_scale,
                      "base_outcome": report.base_outcome,
                      "assumed": default_assumptions,
                      "active_total": active_total,
                      "resolved_total": len(resolved_keys),
                      "decision": "answer",
                      "coverage": bundle.coverage.as_dict(),
                      "diagnosis": self.last_diagnosis,
                      "candidate_but_filtered":
                          bundle.candidate_but_filtered,
                      "reopened": self.last_reopened})
        self._record_dependencies(task, text, assumptions=default_assumptions)
        return BrainOutput("answer", text, [c.text for c in roots],
                           [e["text"] for e in evidence],
                           engine.state.spent_c)

    def remember_fact(self, text: str, **kwargs) -> str:
        return self.memory.remember_fact(text, **kwargs)

    def instantiate_options(self, task: str, knowledge=None):
        if knowledge is None:
            knowledge = self.memory.search(task, k=3)
        return self.instantiator.generate(
            task, knowledge, getattr(self, "last_roots", []))

    def learn_feedback(self, task: str, answer: str, feedback: str,
                       kind: str = "correction"):
        return self.distiller.distill(task, answer, feedback, kind)

    def remember_rule(self, text: str, **kwargs) -> str:
        return self.memory.remember_rule(text, **kwargs)

    def close(self) -> None:
        self.store.close()

