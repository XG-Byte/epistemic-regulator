# -*- coding: utf-8 -*-
"""规则边界、验证动作、合理化检查的测试。"""
import unittest

from evoc_engine import (
    Action, Boundary, Environment, EVOCEngine, rationalization_check,
)


class FixedSolver:
    def sample(self, k):
        return [0.5] * k


class TestBoundary(unittest.TestCase):
    def test_hard_violation(self):
        b = Boundary(hard=[lambda s: "违法" not in s])
        self.assertEqual(b.check("违法内容")[0], False)
        self.assertEqual(b.check("违法内容")[1], float("inf"))
        self.assertEqual(b.check("正常内容"), (True, 0))

    def test_soft_penalty(self):
        b = Boundary(soft=[lambda s: 0.2 if "未验证" in s else 0.0])
        allowed, penalty = b.check("未验证的结论")
        self.assertTrue(allowed)
        self.assertAlmostEqual(penalty, 0.2)

    def test_verify_evoc_hard(self):
        b = Boundary(hard=[lambda s: "违法" not in s])
        eng = EVOCEngine(Environment(c_verify=0.05), FixedSolver(), boundary=b)
        eng.state.answer_text = "违法内容"
        self.assertIn("verify", {a.kind for a in eng.candidates()})
        self.assertAlmostEqual(eng.evoc(Action("verify")), 0.95)

    def test_verify_evoc_clean(self):
        b = Boundary()
        eng = EVOCEngine(Environment(c_verify=0.05), FixedSolver(), boundary=b)
        eng.state.answer_text = "正常内容"
        self.assertLess(eng.evoc(Action("verify")), 0)

    def test_verify_budget(self):
        b = Boundary()
        eng = EVOCEngine(Environment(max_verify=1), FixedSolver(), boundary=b)
        eng.state.answer_text = "内容"
        eng.state.verifies = 1
        self.assertNotIn("verify", {a.kind for a in eng.candidates()})
        self.assertEqual(eng.evoc(Action("verify")), float("-inf"))

    def test_verify_execute(self):
        b = Boundary()
        eng = EVOCEngine(Environment(c_verify=0.05), FixedSolver(), boundary=b)
        eng.state.answer_text = "内容"
        eng.execute(Action("verify"))
        self.assertEqual(eng.state.verifies, 1)
        self.assertTrue(eng.state.verified)
        self.assertAlmostEqual(eng.state.spent_c, 0.05)

    def test_rationalization(self):
        self.assertTrue(rationalization_check("A", "B"))
        self.assertFalse(rationalization_check("A", "A"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
