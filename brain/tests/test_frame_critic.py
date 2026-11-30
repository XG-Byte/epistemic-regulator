# -*- coding: utf-8 -*-
"""目标自洽性 reframe 测试。"""
import unittest

from brain.core import ExternalBrain
from brain.frame_critic import critique_goal, horizon_months
from brain.goal_frame import parse_goal


class TestFrameCritic(unittest.TestCase):
    def test_extreme_money_goal_reframed(self):
        f = parse_goal("我现有资金1000元，两个月后将资金做到10000元。")
        c = critique_goal(f)
        self.assertTrue(c.triggered)
        self.assertAlmostEqual(c.multiple, 10.0)
        self.assertTrue(c.alternatives)

    def test_modest_goal_not_reframed(self):
        f = parse_goal("我现有资金1000元，两个月后做到1500元。")
        self.assertFalse(critique_goal(f).triggered)

    def test_horizon_parsing(self):
        self.assertEqual(horizon_months("两个月"), 2)
        self.assertEqual(horizon_months("3年"), 36)

    def test_brain_returns_reframe_without_ask(self):
        brain = ExternalBrain(":memory:")
        out = brain.think("我现有资金1000元，两个月后将资金做到10000元。")
        self.assertEqual(out.kind, "reframe")
        self.assertIn("替代框架", out.text)
        brain.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
