# -*- coding: utf-8 -*-
"""DeepSeek / OpenAI 兼容 LLM 适配器 + Solver/Judge/Answerer。

密钥只从环境变量读取：
    DEEPSEEK_API_KEY
    DEEPSEEK_BASE_URL（默认 https://api.deepseek.com）
    DEEPSEEK_MODEL（默认 deepseek-chat）
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request


class DeepSeekLLM:
    def __init__(self, api_key: str | None = None,
                 base_url: str | None = None,
                 model: str | None = None,
                 timeout: float = 60.0, meta=None):
        self.api_key = api_key or os.getenv("DEEPSEEK_API_KEY", "")
        self.base_url = (base_url or os.getenv(
            "DEEPSEEK_BASE_URL", "https://api.deepseek.com")).rstrip("/")
        self.model = model or os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        self.timeout = timeout
        self.meta = meta
        if not self.api_key:
            raise ValueError("缺少 DEEPSEEK_API_KEY（请用环境变量，不要写进代码）")

    def set_meta(self, meta) -> None:
        self.meta = meta

    def _messages(self, prompt: str) -> list[dict]:
        messages = []
        if self.meta is not None:
            system = self.meta.system_prompt()
            if system:
                messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        return messages

    def complete(self, prompt: str, temperature: float = 0.2,
                 max_tokens: int = 300) -> str:
        body = json.dumps({
            "model": self.model,
            "messages": self._messages(prompt),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=body,
            headers={
                "Authorization": "Bearer " + self.api_key,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "ignore")[:500]
            raise RuntimeError("DeepSeek HTTP %s: %s" % (e.code, detail))
        return data["choices"][0]["message"]["content"]


class LLMJudge:
    def __init__(self, llm):
        self.llm = llm

    def score(self, task: str, answer: str) -> float:
        prompt = (
            "你是严格评审。请按正确性与相关性给答案打 0-1 分。\n"
            "任务：%s\n答案：%s\n"
            "只返回 JSON：{\"score\": 0.0}" % (task, answer)
        )
        raw = self.llm.complete(prompt)
        m = re.search(r"\{.*?\}", raw, re.S)
        if not m:
            return 0.5
        try:
            return max(0.0, min(1.0, float(json.loads(m.group(0))["score"])))
        except Exception:
            return 0.5


class LLMSolver:
    def __init__(self, llm, judge=None, fast: bool = False):
        self.llm = llm
        self.fast = fast
        self.judge = None if fast else (judge or LLMJudge(llm))
        self.calls = 0
        self.task = ""
        self.context: list[str] = []
        self.records: list[dict] = []

    def sample(self, k: int) -> list[float]:
        scores = []
        for _ in range(k):
            ctx = "\n".join(self.context) if self.context else "（无）"
            prompt = (
                "你是严谨的助手。任务：%s\n参考信息：\n%s\n"
                "请给出一个简洁答案，200 字以内。" % (self.task, ctx)
            )
            text = self.llm.complete(prompt)
            self.calls += 1
            score = 0.5 if self.judge is None else self.judge.score(
                self.task, text)
            if self.judge is not None:
                self.calls += 1
            self.records.append({"text": text, "score": score})
            scores.append(score)
        return scores


class LLMAnswerer:
    def __init__(self, solver: LLMSolver):
        self.solver = solver

    def answer(self, state, branch: bool) -> str:
        if not self.solver.records:
            return ""
        return max(self.solver.records, key=lambda r: r["score"])["text"]
