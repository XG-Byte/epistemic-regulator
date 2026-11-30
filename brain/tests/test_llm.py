# -*- coding: utf-8 -*-
"""DeepSeek 适配器测试（不发起网络请求）。"""
import os
import unittest
from unittest.mock import patch

from brain.llm import DeepSeekLLM, LLMAnswerer, LLMJudge, LLMSolver


class FakeLLM:
    def complete(self, prompt, temperature=0.2):
        if "只返回 JSON" in prompt:
            return '{"score": 0.8}'
        return "候选答案"


class TestLLM(unittest.TestCase):
    def test_solver_and_answerer(self):
        solver = LLMSolver(FakeLLM())
        solver.task = "测试任务"
        scores = solver.sample(2)
        self.assertEqual(scores, [0.8, 0.8])
        self.assertEqual(len(solver.records), 2)
        self.assertEqual(LLMAnswerer(solver).answer(None, False), "候选答案")

    def test_judge(self):
        self.assertAlmostEqual(LLMJudge(FakeLLM()).score("t", "a"), 0.8)

    def test_missing_key(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": ""}, clear=False):
            with self.assertRaises(ValueError):
                DeepSeekLLM()

    def test_construct_with_key(self):
        llm = DeepSeekLLM(api_key="sk-not-a-real-key", model="deepseek-chat")
        self.assertEqual(llm.model, "deepseek-chat")


if __name__ == "__main__":
    unittest.main(verbosity=2)

