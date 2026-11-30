# -*- coding: utf-8 -*-
"""最小网关：R 的写入 + K 的检索，业务层不再直连 store。"""
from __future__ import annotations

from .store import Store
from .textutil import is_knowledge, is_valid, similarity


class DomainGateway:
    def __init__(self, store: Store):
        self.store = store

    def add_raw_event(self, kind: str, task: str, content: str,
                      source: str = "", meta: dict | None = None) -> str:
        return self.store.add_raw_event(kind, task, content, source, meta)

    def add_fact(self, text: str, source: str = "observed",
                 confidence: float = 0.5, meta: dict | None = None) -> str:
        return self.store.add_fact(text, source, confidence, meta=meta)

    def add_rule(self, text: str, source: str = "declared",
                 confidence: float = 0.5, meta: dict | None = None) -> str:
        return self.store.add_rule(text, source, confidence, meta=meta)

    def search_knowledge(self, query: str, k: int = 5,
                         domain: str | None = None) -> list[dict]:
        items = []
        for f in self.store.all_facts():
            if not is_knowledge(f) or not is_valid(f):
                continue
            if domain and self._domain(f) != domain:
                continue
            items.append({"kind": "fact", "id": f["id"], "text": f["text"],
                          "source": f["source"],
                          "confidence": f["confidence"]})
        for r in self.store.all_rules():
            if not is_knowledge(r) or not is_valid(r):
                continue
            if domain and self._domain(r) != domain:
                continue
            items.append({"kind": "rule", "id": r["id"], "text": r["text"],
                          "source": r["source"],
                          "confidence": r["confidence"]})

        scored = []
        for it in items:
            s = similarity(query, it["text"])
            if s > 0:
                scored.append((s, it))
        scored.sort(key=lambda x: -x[0])
        return [dict(it, score=round(s, 4)) for s, it in scored[:k]]

    @staticmethod
    def _domain(item: dict) -> str:
        import json
        try:
            return json.loads(item.get("meta") or "{}").get("domain", "")
        except Exception:
            return ""
