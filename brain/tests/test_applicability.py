# -*- coding: utf-8 -*-
"""机制适用性测试：英语目标不应生成 legal/risk unknown。"""
import unittest

from brain.applicability import applicable_slots
from brain.goal_frame import parse_goal


class TestApplicability(unittest.TestCase):
    def test_finance_has_legal_and_risk(self):
        task = "我现有资金1000元，两个月后将资金做到10000元。"
        slots = applicable_slots(task, parse_goal(task))
        self.assertIn("environment_legal", slots)
        self.assertIn("risk", slots)

    def test_english_has_no_legal_or_risk(self):
        task = "我想在三个月内从零学到能用英语日常交流。"
        slots = applicable_slots(task, parse_goal(task))
        self.assertNotIn("environment_legal", slots)
        self.assertNotIn("risk", slots)
        self.assertIn("baseline", slots)


if __name__ == "__main__":
    unittest.main(verbosity=2)
