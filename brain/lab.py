# -*- coding: utf-8 -*-
"""靶场 Episode 记录器：记录动作、成本、结果，供知识/决策沉淀。"""
from __future__ import annotations

import json
import uuid

from .scope_gate import ScopeGate
from .store import Store


class LabRecorder:
    def __init__(self, store: Store, scope: ScopeGate | None = None):
        self.store = store
        self.scope = scope

    def start(self, lab: str, task: str, target: str,
              meta: dict | None = None) -> str:
        if self.scope is not None:
            ok, reason = self.scope.check(target, "passive")
            if not ok:
                raise PermissionError(reason)
        episode_id = uuid.uuid4().hex
        self.store.add_lab_episode(episode_id, lab, task, target, meta)
        return episode_id

    def action(self, episode_id: str, action: str, target: str,
               success: bool = False, info_gain: float = 0.0,
               cost: float = 0.0, active: bool = False,
               human_approved: bool = False,
               meta: dict | None = None) -> None:
        if active:
            if self.scope is None:
                raise PermissionError("no scope gate configured")
            ok, reason = self.scope.check(target, "active", human_approved)
            if not ok:
                raise PermissionError(reason)
        episode = self.store.get_lab_episode(episode_id)
        if episode is None:
            raise KeyError(episode_id)
        actions = json.loads(episode.get("actions") or "[]")
        actions.append({
            "action": action, "target": target, "success": bool(success),
            "info_gain": info_gain, "cost": cost,
            "human_approved": bool(human_approved), "meta": meta or {},
        })
        self.store.update_lab_episode(
            episode_id, actions=actions,
            cost=float(episode.get("cost") or 0.0) + cost)

    def finish(self, episode_id: str, outcome: float = 0.0,
               success: bool = False, meta: dict | None = None) -> bool:
        return self.store.update_lab_episode(
            episode_id, outcome=outcome, success=success, meta=meta)

    def get(self, episode_id: str) -> dict | None:
        return self.store.get_lab_episode(episode_id)
