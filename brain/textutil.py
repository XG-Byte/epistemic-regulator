# -*- coding: utf-8 -*-
"""D/K 判定的唯一真相（过渡形态，P1 拆表后由 domain 接管）。"""
from __future__ import annotations

import json
import time


def is_valid(item: dict, now: float | None = None) -> bool:
    """time validity；None/0 表示不设边界。"""
    now = time.time() if now is None else now
    try:
        vf = float(item.get("valid_from") or 0)
    except Exception:
        vf = 0.0
    try:
        vt = float(item.get("valid_to") or 0)
    except Exception:
        vt = 0.0
    if vf and now < vf:
        return False
    if vt and now > vt:
        return False
    return True


def is_knowledge(item: dict) -> bool:
    """K 区：approved，或历史遗留无 status。"""
    try:
        meta = json.loads(item.get("meta") or "{}")
    except Exception:
        meta = {}
    return meta.get("status") in (None, "approved")


def is_draft(item: dict) -> bool:
    try:
        meta = json.loads(item.get("meta") or "{}")
    except Exception:
        meta = {}
    return meta.get("status") == "draft"


def bigrams(s: str) -> set[str]:
    s = "".join(ch for ch in s
                if "\u4e00" <= ch <= "\u9fff" or ch.isalnum())
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def similarity(a: str, b: str) -> float:
    A, B = bigrams(a), bigrams(b)
    return len(A & B) / max(len(A | B), 1)
