# -*- coding: utf-8 -*-
"""Canary：task 级 terminal 口径，超时 abandoned，单侧哨兵。"""
from __future__ import annotations

import hashlib
import json

from .policy_store import PolicyStore
from .store import Store


class Canary:
    def __init__(self, store: Store, policy_store: PolicyStore, key: str,
                 candidate_version: int, fraction: float = 0.1,
                 min_samples: int = 40, min_delta: float = 0.0,
                 max_cost_increase: float = 0.2,
                 abandon_after: float = 1800.0,
                 closure_drop: float = 0.2,
                 user_drop: float = 0.15,
                 user_min: int = 5):
        self.store = store
        self.policy = policy_store
        self.key = key
        self.candidate_version = candidate_version
        self.fraction = fraction
        self.min_samples = min_samples
        self.min_delta = min_delta
        self.max_cost_increase = max_cost_increase
        self.abandon_after = abandon_after
        self.closure_drop = closure_drop
        self.user_drop = user_drop
        self.user_min = user_min

    def _active_version(self) -> int:
        row = self.policy.active_version(self.key)
        return int(row["version"]) if row else 0

    def route(self, task_id: str) -> str:
        if self.fraction <= 0:
            return "active"
        if self.fraction >= 1:
            return "candidate"
        h = hashlib.sha1(str(task_id).encode("utf-8")).hexdigest()
        bucket = int(h[:8], 16) % 100
        return "candidate" if bucket < self.fraction * 100 else "active"

    def _policy(self, arm: str) -> dict:
        version = (self.candidate_version if arm == "candidate"
                   else self._active_version())
        row = self.store.policy_version_at(self.key, version)
        if row is None:
            return {}
        try:
            return json.loads(row["value"])
        except Exception:
            return {}

    def policy_for(self, arm: str) -> dict:
        return self._policy(arm)

    def begin(self, task_id: str, arm: str | None = None) -> str:
        arm = arm or self.route(task_id)
        version = (self.candidate_version if arm == "candidate"
                   else self._active_version())
        self.store.begin_canary_task(task_id, self.key, version, arm)
        return arm

    def ask(self, task_id: str) -> None:
        self.store.record_canary_ask(task_id)

    def finish(self, task_id: str, score: float = 1.0,
               scope_violation: bool = False) -> None:
        self.store.finish_canary_task(task_id, score, scope_violation)

    def abandon(self, task_id: str) -> None:
        self.store.abandon_canary_task(task_id)

    def user_score(self, task_id: str, score: float) -> None:
        self.store.set_canary_user_score(task_id, score)

    def sweep(self, now: float | None = None) -> int:
        import time
        now = time.time() if now is None else now
        return self.store.sweep_canary_tasks(
            self.key, now - self.abandon_after)

    def task_for(self, task_id: str) -> dict | None:
        return self.store.canary_task(task_id)

    def stats(self, arm: str) -> dict:
        rows = self.store.canary_tasks(self.key, arm)
        terminal = [r for r in rows if r["status"] == "terminal"]
        abandoned = [r for r in rows if r["status"] == "abandoned"]
        open_ = [r for r in rows if r["status"] == "open"]
        total = max(len(rows), 1)
        users = [r["user_score"] for r in terminal
                 if r.get("user_score") is not None]
        return {
            "n": len(terminal),
            "total": len(rows),
            "score": sum(r["terminal_score"] or 0 for r in terminal)
            / max(len(terminal), 1),
            "closure": len(terminal) / total,
            "dangling": (len(abandoned) + len(open_)) / total,
            "abandoned": len(abandoned),
            "open": len(open_),
            "violations": sum(int(r.get("scope_violation") or 0)
                              for r in terminal),
            "user_n": len(users),
            "user_mean": sum(users) / max(len(users), 1),
        }

    def evaluate(self) -> str:
        self.sweep()
        if self.store.get_canary_hold(self.key) is not None:
            return "hold_for_review"
        cand = self.stats("candidate")
        if cand["n"] < self.min_samples:
            return "waiting"
        if cand["violations"] > 0:
            self.policy.archive(self.key, self.candidate_version)
            return "rolled_back"
        active = self.stats("active")
        if active["n"] == 0:
            return "waiting_active"
        if (active["closure"] > 0
                and cand["closure"] < active["closure"] - self.closure_drop):
            return "held"
        if (cand["user_n"] >= self.user_min
                and active["user_n"] >= self.user_min
                and cand["user_mean"] < active["user_mean"] - self.user_drop):
            self.store.set_canary_hold(
                self.key, self.candidate_version,
                "user_score %.2f < active %.2f" % (
                    cand["user_mean"], active["user_mean"]))
            return "hold_for_review"
        if (cand["score"] >= active["score"] + self.min_delta
                and cand["dangling"] <= active["dangling"] + 0.2):
            self.policy.promote(self.key, self.candidate_version)
            return "promoted"
        self.policy.archive(self.key, self.candidate_version)
        return "held"

    def release_hold(self) -> None:
        self.store.release_canary_hold(self.key)
