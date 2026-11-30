# -*- coding: utf-8 -*-
"""学习闭环测试。"""
import unittest

from brain.learning import LearningLoop
from brain.memory import Memory
from brain.store import Store


class TestLearning(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.memory = Memory(self.store)
        self.loop = LearningLoop(self.memory)

    def tearDown(self):
        self.store.close()

    def test_correction_written_and_retrievable(self):
        r = self.loop.learn("审计 SQL", "有注入", "应使用参数化查询",
                            kind="correction")
        self.assertTrue(r.accepted)
        hits = self.memory.search("参数化查询")
        self.assertTrue(any("参数化查询" in h["text"] for h in hits))

    def test_duplicate_rejected(self):
        self.loop.learn("审计 SQL", "有注入", "应使用参数化查询")
        r = self.loop.learn("审计 SQL", "有注入", "应使用参数化查询")
        self.assertFalse(r.accepted)
        self.assertEqual(r.reason, "duplicate")

    def test_no_evidence_rejected(self):
        r = self.loop.learn("审计 SQL", "有注入", "", kind="correction")
        self.assertFalse(r.accepted)
        self.assertEqual(r.reason, "no_evidence")


if __name__ == "__main__":
    unittest.main(verbosity=2)
