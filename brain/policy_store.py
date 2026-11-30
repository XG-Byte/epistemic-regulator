# -*- coding: utf-8 -*-
"""策略版本库：先验/参数的候选、激活、回滚。"""
from __future__ import annotations

import json

from .store import Store


class PolicyStore:
    def __init__(self, store: Store):
        self.store = store

    def put(self, key: str, value: dict, status: str = "candidate",
            reason: str = "") -> int:
        return self.store.append_policy_version(key, value, status, reason)

    def active_version(self, key: str) -> dict | None:
        return self.store.active_policy_version(key)

    def active(self, key: str) -> dict | None:
        row = self.active_version(key)
        if row is None:
            return None
        try:
            return json.loads(row["value"])
        except Exception:
            return None

    def versions(self, key: str) -> list[dict]:
        return self.store.policy_versions(key)

    def promote(self, key: str, version: int) -> bool:
        return self.store.activate_policy_version(key, version)

    def archive(self, key: str, version: int) -> bool:
        return self.store.archive_policy_version(key, version)

    def latest_candidate(self, key: str) -> dict | None:
        candidates = [r for r in self.versions(key)
                      if r["status"] == "candidate"]
        return candidates[-1] if candidates else None

    def rollback(self, key: str, version: int,
                 reason: str = "rollback") -> int | None:
        row = self.store.policy_version_at(key, version)
        if row is None:
            return None
        try:
            value = json.loads(row["value"])
        except Exception:
            return None
        return self.put(key, value, "active",
                        "%s to v%d" % (reason, version))
