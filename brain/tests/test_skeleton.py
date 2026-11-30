# -*- coding: utf-8 -*-
"""廉价骨架与粗筛测试。"""
import unittest
from types import SimpleNamespace

from brain.skeleton import (Skeleton, SkeletonEvaluator, coarse_filter,
                           parse_number)


class TestSkeleton(unittest.TestCase):
    def test_parse_number(self):
        self.assertEqual(parse_number("1万"), 10000)
        self.assertEqual(parse_number("20%"), 0.2)
        self.assertEqual(parse_number("1000元"), 1000)

    def test_evaluator_directions(self):
        ev = SkeletonEvaluator(Skeleton(
            required_capital=5000, available_capital=1000,
            survival_cost=500, expected_return=2000,
            ruin_probability=0.5, time_required=10,
            time_available=20))
        self.assertEqual(ev.outcome({"capital": 1000}).direction,
                         "conditional")
        self.assertEqual(ev.outcome({"capital": 6000, "time": 20}).direction,
                         "feasible")
        self.assertEqual(ev.outcome({"legal": 0}).direction, "infeasible")

    def test_coarse_filter(self):
        cheap = SimpleNamespace(capital_required="1000",
                                time_per_week="10", legal="legal")
        huge = SimpleNamespace(capital_required="100000",
                               time_per_week="10", legal="legal")
        illegal = SimpleNamespace(capital_required="1000",
                                  time_per_week="10", legal="illegal")
        out = coarse_filter([cheap, huge, illegal], capital=2000,
                            time_hours=20)
        self.assertEqual(out, [cheap])


if __name__ == "__main__":
    unittest.main(verbosity=2)
