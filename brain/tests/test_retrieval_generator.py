# -*- coding: utf-8 -*-
"""检索驱动生成 + 学习后检索验证。"""
import json
import unittest

from brain.learning import LearningLoop
from brain.memory import Memory
from brain.retrieval_generator import RetrievalGenerator
from brain.store import Store


class FakeLLM:
    def __init__(self):
        self.prompts = []

    def complete(self, prompt, **kwargs):
        self.prompts.append(prompt)
        return json.dumps([{
            "id": "o1", "name": "参数化查询修复",
            "mechanism": "用占位符绑定参数",
            "evidence": "k1", "execution_steps": ["改 execute"],
        }], ensure_ascii=False)


class TestRetrievalGenerator(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.memory = Memory(self.store)
        self.llm = FakeLLM()

    def tearDown(self):
        self.store.close()

    def test_learning_changes_retrieval_prompt(self):
        gen = RetrievalGenerator(self.llm, self.memory)
        before = gen.generate("SQL 注入审计")
        self.assertEqual(before[0].source, "hypothesis")
        self.assertIn("（知识库无命中）", self.llm.prompts[-1])

        r = LearningLoop(self.memory).learn(
            "SQL 注入审计", "", "发现拼接 SQL 必须改用参数化查询",
            kind="correction")
        self.assertTrue(r.accepted)

        after = gen.generate("SQL 注入审计")
        self.assertIn(r.item_id, self.llm.prompts[-1])
        self.assertIn("参数化查询", self.llm.prompts[-1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
