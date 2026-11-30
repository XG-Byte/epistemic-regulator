# -*- coding: utf-8 -*-
"""可移动部件的接口（Protocol）与通用数据类。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class KnowledgeItem:
    text: str
    kind: str = "fact"          # entity|concept|fact|rule|procedure|example
    source: str = ""
    quote: str = ""
    confidence: float = 0.5
    status: str = "draft"       # draft|approved|deprecated
    doc_id: str = ""            # 溯源：哪份文档
    anchor: str = ""            # 溯源：doc_id#chunk_NN[/n]


@dataclass
class VerificationResult:
    """一次「过期知识重验证」的结果。"""
    is_updated: bool              # 外部源是否给出了更新
    new_content: str = ""
    new_ref: str = ""             # 更新后的引用（含新版本）
    cost: float = 0.0
    source: str = "external"
    note: str = ""
    version: str = ""             # 外部源声明的文档版本（2024-11），用于防回滚
    signature: str = ""           # 对 (version, new_content) 的签名，用于防投毒


class Verifier(Protocol):
    """外部验证器：拿着一个过期引用，去源头问「现在是什么」。"""

    def verify(self, need: str, expired_ref: str) -> VerificationResult: ...


class MemoryPort(Protocol):
    def search(self, query: str, k: int = 5) -> list[dict]: ...
    def remember_fact(self, text: str, **kwargs) -> str: ...
    def remember_rule(self, text: str, **kwargs) -> str: ...
    def remember_episode(self, task: str, summary: str, **kwargs) -> str: ...


class KnowledgePort(Protocol):
    def facts(self) -> list[dict]: ...
    def rules(self) -> list[dict]: ...


class ModelPort(Protocol):
    def complete(self, prompt: str) -> str: ...


class DecisionPort(Protocol):
    def think(self, task: str): ...

