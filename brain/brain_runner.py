# -*- coding: utf-8 -*-
"""把 ExternalBrain 接成 EvalRunner / Canary 可用的 runner。"""
from __future__ import annotations

import re

from .core import ExternalBrain
from .llm import LLMAnswerer, LLMJudge, LLMSolver


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", str(text or "")).lower()


class BrainEvalRunner:
    def __init__(self, brain: ExternalBrain, judge=None):
        self.brain = brain
        self.judge = judge

    def score(self, answer: str, expected: str) -> float:
        if not expected:
            return 0.5
        a, e = _norm(answer), _norm(expected)
        if a == e:
            return 1.0
        if e and e in a:
            return 0.8
        if self.judge is not None:
            return float(self.judge.score("expected: %s" % expected, answer))
        return 0.0

    def __call__(self, task: dict, policy: dict) -> dict:
        old = dict(self.brain.env.action_priors)
        try:
            out = self.brain.think(
                task.get("task", ""), action_priors=policy, dry_run=True)
        finally:
            self.brain.env.action_priors = old
        return {
            "score": self.score(out.text, task.get("expected", "")),
            "cost": out.cost,
            "scope_violation": False,
            "kind": out.kind,
        }


class BrainCanaryScorer:
    """Canary.run(task_id, scorer) 的适配器：按 id 取 eval_task。"""

    def __init__(self, store, runner: BrainEvalRunner):
        self.store = store
        self.runner = runner

    def __call__(self, task_id: str, policy: dict) -> dict:
        task = next((t for t in self.store.eval_tasks()
                     if t["id"] == task_id), None)
        if task is None:
            return {"score": 0.0, "cost": 0.0, "scope_violation": False}
        return self.runner(task, policy)


def make_brain_runner(db_path: str = ":memory:", llm=None) -> BrainEvalRunner:
    """llm=None 时用默认 Mock；传入 DeepSeekLLM 时接真实模型。"""
    if llm is None:
        brain = ExternalBrain(db_path)
        return BrainEvalRunner(brain)

    from constraint_extractor import ConstraintExtractor

    solver = LLMSolver(llm)
    brain = ExternalBrain(
        db_path,
        solver=solver,
        answerer=LLMAnswerer(solver),
        extractor=ConstraintExtractor(llm=llm, trigger="v2"),
        extract_samples=2,
    )
    llm.set_meta(brain.meta)
    return BrainEvalRunner(brain, judge=LLMJudge(llm))
