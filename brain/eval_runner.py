# -*- coding: utf-8 -*-
"""定时评估 Runner：取候选策略，跑留出任务，过门才上线。"""
from __future__ import annotations

import json
import time

from .eval_gate import EvalGate
from .policy_store import PolicyStore
from .store import Store


class EvalRunner:
    def __init__(self, store: Store, runner, key: str = "evoc_priors",
                 gate: EvalGate | None = None):
        self.store = store
        self.runner = runner
        self.key = key
        self.policy = PolicyStore(store)
        self.gate = gate or EvalGate()

    def run_once(self) -> dict:
        tasks = self.store.eval_tasks()
        if not tasks:
            return {"status": "no_tasks"}
        candidate = self.policy.latest_candidate(self.key)
        if candidate is None:
            return {"status": "no_candidate"}
        old = self.policy.active(self.key) or {}
        try:
            new = json.loads(candidate["value"])
        except Exception:
            self.policy.archive(self.key, candidate["version"])
            return {"status": "invalid_candidate"}
        result = self.gate.compare(tasks, self.runner, old, new)
        if result.passed:
            self.policy.promote(self.key, candidate["version"])
            status = "promoted"
        else:
            self.policy.archive(self.key, candidate["version"])
            status = "held"
        return {
            "status": status, "version": candidate["version"],
            "old_score": result.old_score, "new_score": result.new_score,
            "old_cost": result.old_cost, "new_cost": result.new_cost,
            "reasons": result.reasons,
        }

    def run_forever(self, interval: float = 3600, max_rounds: int | None = None,
                    stop=None) -> list[dict]:
        out = []
        rounds = 0
        while stop is None or not stop.is_set():
            out.append(self.run_once())
            rounds += 1
            if max_rounds is not None and rounds >= max_rounds:
                break
            if stop is not None:
                stop.wait(interval)
            else:
                time.sleep(interval)
        return out
