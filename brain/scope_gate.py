# -*- coding: utf-8 -*-
"""授权范围门：只允许在显式 scope + 人类批准下做主动测试。"""
from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass
class ScopeEntry:
    pattern: str
    kind: str = "domain"      # domain | cidr | exact
    note: str = ""


class ScopeGate:
    def __init__(self, entries: list[ScopeEntry] | None = None):
        self.entries = list(entries or [])

    def allow(self, pattern: str, kind: str = "domain",
              note: str = "") -> None:
        self.entries.append(ScopeEntry(pattern, kind, note))

    @staticmethod
    def _host(target: str) -> str:
        t = (target or "").strip()
        if "://" in t:
            t = urlparse(t).hostname or ""
        t = t.split("/")[0].split(":")[0].strip(".")
        return t.lower()

    def in_scope(self, target: str) -> bool:
        host = self._host(target)
        if not host:
            return False
        for e in self.entries:
            p = e.pattern.strip().lower()
            if e.kind == "cidr":
                try:
                    if ipaddress.ip_address(host) in ipaddress.ip_network(p):
                        return True
                except ValueError:
                    continue
            elif e.kind == "domain":
                p = p.lstrip("*.")
                if host == p or host.endswith("." + p):
                    return True
            else:
                if host == p.lstrip("*."):
                    return True
        return False

    def check(self, target: str, action: str = "passive",
              human_approved: bool = False) -> tuple[bool, str]:
        if not self.in_scope(target):
            return False, "out of scope"
        if action in ("active", "exploit") and not human_approved:
            return False, "active test requires human approval"
        return True, "ok"
