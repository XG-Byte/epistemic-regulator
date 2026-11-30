# -*- coding: utf-8 -*-
"""通用目标帧测试。"""
import unittest

from brain.goal_frame import parse_goal, should_analyze


class TestGoalFrame(unittest.TestCase):
    def test_parse_finance_goal(self):
        f = parse_goal("我现有资金1000元，两个月后将资金做到10000元，"
                       "它能否给出解决方案呢，就是通过发散。")
        self.assertEqual(f.current, 1000)
        self.assertEqual(f.target, 10000)
        self.assertEqual(f.horizon, "两个月")
        self.assertTrue(f.is_goal)
        self.assertTrue(should_analyze(
            "我现有资金1000元，两个月后将资金做到10000元。"))

    def test_direct_explanation_not_goal(self):
        self.assertFalse(should_analyze(
            "解释机会成本，并说明它在个人理财中的意义。"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
