# -*- coding: utf-8 -*-
"""敏感度 producer 与来源埋点测试。"""
import unittest

from brain.goal_frame import parse_goal
from brain.sensitivity_producer import GenericSensitivityProducer, infer_slot
from constraint_extractor import Constraint

TASK = "我现有资金1000元，两个月后将资金做到10000元。"


class TestProducer(unittest.TestCase):
    def test_goal_constraints_are_measured(self):
        frame = parse_goal(TASK)
        cs = [
            Constraint("本金", 0.8, 0.8, 0.9, dimension="resources"),
            Constraint("每周时间", 0.7, 0.8, 0.9, dimension="time"),
            Constraint("当地法律", 0.6, 0.8, 0.9, dimension="environment_legal"),
        ]
        report = GenericSensitivityProducer().produce(TASK, frame, cs)
        self.assertEqual(report.fallback, 0)
        self.assertGreater(report.measured, 0)
        self.assertTrue(all(c.delta_source == "measured"
                            for c in report.constraints))

    def test_semantic_slot(self):
        self.assertEqual(infer_slot("你目前的英语基础属于哪种"), "baseline")
        self.assertEqual(infer_slot("你希望达到哪种交流水平"), "target")
        self.assertEqual(infer_slot("你目前可动用的本金"), "resources")

    def test_producer_is_deterministic(self):
        frame = parse_goal(TASK)
        cs = [Constraint("本金", 0.8, 0.8, 0.9, dimension="resources")]
        p = GenericSensitivityProducer()
        a = p.produce(TASK, frame, cs)
        b = p.produce(TASK, frame, cs)
        self.assertEqual(a.base_outcome, b.base_outcome)
        self.assertEqual(a.deltas, b.deltas)

    def test_skeleton_defaults_are_marked_assumed(self):
        frame = parse_goal(TASK)
        cs = [Constraint("本金", 0.8, 0.8, 0.9, dimension="resources")]
        p = GenericSensitivityProducer()
        r = p.produce(TASK, frame, cs)
        self.assertIn("time", r.assumptions)
        self.assertIn("survival", r.assumptions)
        r2 = p.produce(TASK, frame, cs,
                       resolved_values={"survival": "3000"})
        self.assertNotIn("survival", r2.assumptions)

    def test_non_goal_is_fallback(self):
        frame = parse_goal("解释机会成本")
        cs = [Constraint("x", 0.5, 0.5, 0.5)]
        report = GenericSensitivityProducer().produce("解释机会成本", frame, cs)
        self.assertEqual(report.fallback, 0)
        self.assertEqual(report.constraints[0].delta_source,
                         "not_applicable")


if __name__ == "__main__":
    unittest.main(verbosity=2)
