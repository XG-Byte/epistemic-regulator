# -*- coding: utf-8 -*-
"""记忆层：R 写入、K 检索；业务层不直连 store。"""
from __future__ import annotations

from .gateway import DomainGateway
from .store import Store
from .textutil import bigrams, is_draft, is_knowledge, similarity

# 兼容旧名字；唯一真相已移到 textutil.is_knowledge
_visible = is_knowledge


class Memory:
    def __init__(self, store: Store):
        self.store = store
        self.gateway = DomainGateway(store)

    def remember_episode(self, task: str, summary: str, outcome: float = 0.0,
                         meta: dict | None = None) -> str:
        return self.gateway.add_raw_event(
            "episode", task, summary or "", source="episode", meta=meta)

    def remember_fact(self, text: str, source: str = "observed",
                      confidence: float = 0.5, meta: dict | None = None) -> str:
        return self.gateway.add_fact(text, source, confidence, meta)

    def remember_rule(self, text: str, source: str = "declared",
                      confidence: float = 0.5, meta: dict | None = None) -> str:
        return self.gateway.add_rule(text, source, confidence, meta)

    def search(self, query: str, k: int = 5) -> list[dict]:
        return self.gateway.search_knowledge(query, k)
