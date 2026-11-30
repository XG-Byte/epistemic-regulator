# -*- coding: utf-8 -*-
"""端到端 AnswerPipeline 测试。"""
import unittest

from brain.answer_pipeline import AnswerPipeline
from brain.core import ExternalBrain


class TestAnswerPipeline(unittest.TestCase):
    def setUp(self):
        self.brain = ExternalBrain(":memory:")
        self.pipe = AnswerPipeline(self.brain)

    def tearDown(self):
        self.brain.close()

    def test_answer_has_options(self):
        out = self.pipe.run("解释机会成本")
        self.assertEqual(out.kind, "answer")
        self.assertTrue(out.text)
        self.assertGreaterEqual(len(out.options), 7)

    def test_reframe(self):
        out = self.pipe.run("我现有资金1000元，两个月后做到10000元。")
        self.assertEqual(out.kind, "reframe")
        self.assertTrue(out.reframe["alternatives"])

    def test_ask(self):
        out = self.pipe.run("用20米篱笆围一块矩形菜地，最大面积是多少？")
        self.assertEqual(out.kind, "ask")
        self.assertTrue(out.questions)


if __name__ == "__main__":
    unittest.main(verbosity=2)
