# -*- coding: utf-8 -*-
"""知识层：规则 / 事实 / 约束查询。"""
from __future__ import annotations

from .memory import similarity
from .store import Store


class KnowledgeBase:
    def __init__(self, store: Store):
        self.store = store

    def add_rule(self, text: str, source: str = "declared",
                 confidence: float = 0.5, meta: dict | None = None) -> str:
        return self.store.add_rule(text, source, confidence, meta)

    def add_fact(self, text: str, source: str = "observed",
                 confidence: float = 0.5, meta: dict | None = None) -> str:
        return self.store.add_fact(text, source, confidence, meta=meta)

    def rules(self) -> list[dict]:
        return self.store.all_rules()

    def facts(self) -> list[dict]:
        return self.store.all_facts()

    def constraints_for(self, task: str) -> list[str]:
        rules = self.rules()
        matched = [r for r in rules if similarity(task, r["text"]) > 0]
        return [r["text"] for r in (matched or rules)]
