# -*- coding: utf-8 -*-
"""反事实敏感度测试。"""
import unittest

from brain.sensitivity import (CounterfactualSensitivity, Sensitivity,
                               Unknown, apply_to_constraints)
from constraint_extractor import Constraint


class TestSensitivity(unittest.TestCase):
    def test_ranks_high_impact_and_stops(self):
        unknowns = [
            Unknown("capital", "本金多少", 1000, 10000),
            Unknown("time", "每周投入", 0, 40),
        ]
        evaluator = lambda a: a["capital"] + 10 * a["time"]
        engine = CounterfactualSensitivity(ask_threshold=0.5)
        results = engine.analyze(unknowns, evaluator, interactions=False)
        self.assertEqual(results[0].name, "capital")
        self.assertTrue(results[0].flips)
        self.assertEqual(engine.next_question(results).name, "capital")
        self.assertIn("time", engine.assumptions(results))

    def test_boolean_conclusion_flip(self):
        unknowns = [Unknown("capital", "本金多少", 1000, 10000)]
        evaluator = lambda a: 1.0 if a["capital"] >= 5000 else 0.0
        results = CounterfactualSensitivity().analyze(
            unknowns, evaluator, interactions=False)
        self.assertTrue(results[0].flips)

    def test_interaction_detected(self):
        unknowns = [
            Unknown("capital", "本金", 1000, 10000),
            Unknown("time", "时间", 1, 10),
        ]
        evaluator = lambda a: a["capital"] * a["time"]
        results = CounterfactualSensitivity(flip_threshold=100.0).analyze(
            unknowns, evaluator, interactions=True)
        self.assertTrue(any(r.kind == "interaction" for r in results))

    def test_low_info_skeleton_forces_question(self):
        unknowns = [Unknown("capital", "本金", 1000, 10000)]
        evaluator = lambda a: 0.5
        engine = CounterfactualSensitivity()
        results = engine.analyze(unknowns, evaluator, interactions=False)
        self.assertEqual(engine.decide(results, skeleton_info=0.1).reason,
                         "skeleton_low_info")
        self.assertEqual(engine.decide(results, skeleton_info=0.9).reason,
                         "stop")

    def test_categorical_uses_flip(self):
        u = Unknown("legal", "合法吗", 0, 1, base=1, kind="categorical")
        evaluator = lambda a: 1.0 if a["legal"] >= 0.5 else 0.0
        results = CounterfactualSensitivity().analyze(
            [u], evaluator, interactions=False)
        self.assertEqual(results[0].delta, 1.0)
        self.assertTrue(results[0].flips)

    def test_delta_written_to_constraint(self):
        c = Constraint("本金多少", 0.2, 0.8, 0.9, key="capital")
        r = Sensitivity("capital", 1.0, 0.5, 1.5, 0.6, True)
        out = apply_to_constraints([c], [r])
        self.assertEqual(out[0].delta_u, 0.6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
