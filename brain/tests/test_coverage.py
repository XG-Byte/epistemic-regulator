# -*- coding: utf-8 -*-
"""通用维度覆盖测试。"""
import unittest

from brain.coverage import DIMENSIONS, ensure
from brain.goal_frame import parse_goal
from constraint_extractor import Constraint

FIN = ("我现有资金1000元，两个月后将资金做到10000元。")


class TestCoverage(unittest.TestCase):
    def test_missing_dimensions_are_filled(self):
        frame = parse_goal(FIN)
        base = [Constraint("风险偏好", 0.6, 0.7, 0.9,
                           scope="environment", owner="user",
                           kind="preference")]
        out = ensure(FIN, frame, base)
        dims = {c.dimension for c in out}
        for dim in DIMENSIONS:
            self.assertIn(dim, dims)

    def test_idempotent(self):
        frame = parse_goal(FIN)
        first = ensure(FIN, frame, [])
        second = ensure(FIN, frame, first)
        self.assertEqual(len(first), len(second))

    def test_non_goal_skips(self):
        frame = parse_goal("解释机会成本，并说明它在个人理财中的意义。")
        base = [Constraint("风险偏好", 0.6, 0.7, 0.9)]
        self.assertEqual(ensure("解释机会成本", frame, base), base)


if __name__ == "__main__":
    unittest.main(verbosity=2)
