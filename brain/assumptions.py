# -*- coding: utf-8 -*-
"""高影响假设的显式声明与机器审计。"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass

from constraint_extractor import Constraint, ConstraintPipeline


def high_impact_assumptions(roots: list[Constraint]) -> list[Constraint]:
    return [c for c in roots
            if c.scope == "environment"
            and not ConstraintPipeline.is_askable(c)
            and c.impact >= 0.5]


def audit_answer(answer: str, assumptions: list[Constraint]) -> list[str]:
    """答案里必须能定位到高影响假设的 key；否则视为 undeclared。"""
    text = answer or ""
    missing = []
    for c in assumptions:
        key = c.key or ""
        if key and key not in text:
            missing.append(c.text)
    return missing


# ---------------------------------------------------------------- 假设账本

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assumption_uses (
    use_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    answer_id  INTEGER NOT NULL DEFAULT 0,
    key        TEXT NOT NULL,
    text       TEXT NOT NULL DEFAULT '',
    scope      TEXT NOT NULL DEFAULT 'answer',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assumption_key ON assumption_uses(key);
CREATE INDEX IF NOT EXISTS idx_assumption_answer ON assumption_uses(answer_id);
"""


@dataclass(frozen=True)
class AssumptionUse:
    use_id: int
    answer_id: int
    key: str
    text: str
    scope: str
    created_at: float


class AssumptionLedger:
    """记录「这个答案依赖了哪些假设」。**只记录，不判断失效。**

    为什么不判断：假设失效没有边可传 —— 它不是「某个事实变了」，
    而是「前提本身不再成立」。在没有真实数据之前，任何自动判定
    都只能是拍常数，会把不确定性变成静默的错误结论。
    所以这里只做一件事：让「我当时假设了什么」可查。
    """

    def __init__(self, path: str = ":memory:"):
        self.path = path
        self._con = sqlite3.connect(path, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.executescript(_SCHEMA)

    def record(self, answer_id: int, assumptions, scope: str = "answer") -> int:
        """assumptions 可以是 dict{key: text} 或可迭代的 (key, text)。返回新增条数。"""
        if not assumptions:
            return 0
        items = assumptions.items() if hasattr(assumptions, "items") else assumptions
        n = 0
        now = time.time()
        for key, text in items:
            key = str(key or "").strip()
            if not key:
                continue
            self._con.execute(
                "INSERT INTO assumption_uses (answer_id, key, text, scope, created_at)"
                " VALUES (?,?,?,?,?)",
                (int(answer_id or 0), key, str(text or ""), str(scope), now))
            n += 1
        self._con.commit()
        return n

    def for_answer(self, answer_id: int) -> list[AssumptionUse]:
        rows = self._con.execute(
            "SELECT * FROM assumption_uses WHERE answer_id=? ORDER BY use_id",
            (int(answer_id),)).fetchall()
        return [self._to_use(r) for r in rows]

    def history(self, key: str) -> list[AssumptionUse]:
        rows = self._con.execute(
            "SELECT * FROM assumption_uses WHERE key=? ORDER BY use_id",
            (str(key),)).fetchall()
        return [self._to_use(r) for r in rows]

    def keys(self) -> list[str]:
        rows = self._con.execute(
            "SELECT DISTINCT key FROM assumption_uses ORDER BY key").fetchall()
        return [str(r["key"]) for r in rows]

    def __len__(self) -> int:
        return int(self._con.execute(
            "SELECT COUNT(*) FROM assumption_uses").fetchone()[0])

    def close(self) -> None:
        self._con.close()

    @staticmethod
    def _to_use(r) -> AssumptionUse:
        return AssumptionUse(
            use_id=int(r["use_id"]), answer_id=int(r["answer_id"]),
            key=r["key"], text=r["text"], scope=r["scope"],
            created_at=float(r["created_at"]))
