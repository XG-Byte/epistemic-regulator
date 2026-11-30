# -*- coding: utf-8 -*-
"""task 级 unknown / round 状态测试。"""
import unittest

from brain.store import Store


class TestTaskState(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")

    def tearDown(self):
        self.store.close()

    def test_unknown_upsert_and_keys(self):
        self.store.set_task_unknown("t1", "capital", "", "asked", 1,
                                    delta_before=0.6, rank_before=1)
        self.store.set_task_unknown("t1", "capital", "5000", "user", 2,
                                    delta_after=0.1, answer_impact=0.3)
        self.assertEqual(self.store.task_unknown_values("t1"),
                         {"capital": "5000"})
        self.assertEqual(self.store.task_unknown_keys("t1"), {"capital"})
        row = self.store.task_unknowns("t1")[0]
        self.assertEqual(row["delta_before"], 0.6)
        self.assertEqual(row["delta_after"], 0.1)
        self.assertEqual(row["rank_before"], 1)
        self.assertEqual(row["answer_impact"], 0.3)

    def test_rounds_increment(self):
        self.assertEqual(self.store.increment_task_round("t1"), 1)
        self.assertEqual(self.store.increment_task_round("t1"), 2)
        self.assertEqual(self.store.task_round("t1"), 2)

    def test_freeze(self):
        self.store.freeze_task_unknowns("t1", ["a", "b"], 1)
        self.store.freeze_task_unknowns("t1", ["a"], 1)
        self.assertEqual(self.store.task_frozen_keys("t1"), {"a", "b"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
