# -*- coding: utf-8 -*-
"""可复用的 Verifier 实现：URL 可访问性检查、组合检查。"""
from __future__ import annotations

import urllib.error
import urllib.request

from evoc_engine import VerifyResult


class UrlVerifier:
    """检查 URL 是否可访问、是否返回图片。"""

    def __init__(self, timeout: float = 5.0, fetcher=None):
        self.timeout = timeout
        self.fetcher = fetcher or self._default_fetch

    def _default_fetch(self, url: str):
        req = urllib.request.Request(
            url, method="HEAD",
            headers={"User-Agent": "Mozilla/5.0 (EVOC verifier)"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return r.status, r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            if e.code in (403, 405):
                req = urllib.request.Request(
                    url, headers={"User-Agent": "Mozilla/5.0 (EVOC verifier)"}
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return r.status, r.headers.get("Content-Type", "")
            return e.code, ""

    def verify(self, url: str) -> VerifyResult:
        if not url.startswith(("http://", "https://")):
            return VerifyResult(False, 0.5, "not a url", True)
        try:
            status, ctype = self.fetcher(url)
        except Exception as e:
            return VerifyResult(True, 0.0, f"error:{e}", False)
        if status >= 400:
            return VerifyResult(False, 0.5, f"http {status}", True)
        if ctype and "image" not in ctype.lower():
            return VerifyResult(False, 0.3, f"content-type {ctype}", True)
        return VerifyResult(True, 0.0, f"http {status}", True)


class CompositeVerifier:
    """按顺序检查，遇到第一个不通过就停（短路）。"""

    def __init__(self, verifiers):
        self.verifiers = list(verifiers)

    def verify(self, answer: str) -> VerifyResult:
        evidence = []
        for v in self.verifiers:
            r = v.verify(answer)
            evidence.append(r.evidence)
            if not r.allowed:
                return VerifyResult(False, r.penalty, "; ".join(evidence), r.ok)
        return VerifyResult(True, 0.0, "; ".join(evidence), True)
