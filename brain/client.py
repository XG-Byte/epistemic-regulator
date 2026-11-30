# -*- coding: utf-8 -*-
"""外置大脑 HTTP 客户端。"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request


class BrainClient:
    def __init__(self, base: str = "http://127.0.0.1:8765"):
        self.base = base.rstrip("/")

    def _request(self, method: str, path: str, payload: dict | None = None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data,
                                     headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8"))

    def health(self):
        return self._request("GET", "/health")

    def search(self, q: str, k: int = 5):
        return self._request("GET", "/search?" + urllib.parse.urlencode(
            {"q": q, "k": k}))

    def remember(self, kind: str, text: str, source: str = "observed",
                 confidence: float = 0.5):
        return self._request("POST", "/remember", {
            "kind": kind, "text": text, "source": source,
            "confidence": confidence,
        })

    def think(self, task: str, task_id: str | None = None):
        payload = {"task": task}
        if task_id:
            payload["task_id"] = task_id
        return self._request("POST", "/think", payload)

    def feedback(self, task_id: str, constraint_id: str = "",
                 choice: str = "", score: float | None = None,
                 accepted: bool | None = None,
                 kind: str = "choice", unknown_key: str = "",
                 value=None):
        payload = {
            "task_id": task_id,
            "constraint_id": constraint_id,
            "choice": choice,
            "kind": kind,
        }
        if score is not None:
            payload["score"] = score
        if accepted is not None:
            payload["accepted"] = accepted
        if unknown_key:
            payload["unknown_key"] = unknown_key
        if value is not None:
            payload["value"] = value
        return self._request("POST", "/feedback", payload)
