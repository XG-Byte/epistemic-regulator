# -*- coding: utf-8 -*-
"""高影响假设审计测试。"""
import unittest

from brain.assumptions import audit_answer, high_impact_assumptions
from constraint_extractor import Constraint


class TestAssumptions(unittest.TestCase):
    def test_high_impact_and_undeclared(self):
        c = Constraint("是否允许靠墙", 0.9, 0.8, 0.9,
                       scope="environment", owner="ai",
                       kind="ambiguity", key="靠墙")
        self.assertEqual(high_impact_assumptions([c]), [c])
        self.assertEqual(audit_answer("最大面积 25 平方米", [c]), [c.text])
        self.assertEqual(audit_answer("若可靠墙，面积 50；否则 25", [c]), [])

    def test_low_impact_not_audited(self):
        c = Constraint("忽略门厚度", 0.1, 0.2, 0.9,
                       scope="environment", owner="ai",
                       kind="style", key="门")
        self.assertEqual(high_impact_assumptions([c]), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
