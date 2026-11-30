# -*- coding: utf-8 -*-
"""verify 接真实检查工具的测试。"""
import unittest

from evoc_engine import (
    Action, Boundary, CallableVerifier, Environment, EVOCEngine, RuleVerifier,
)


class FixedSolver:
    def sample(self, k):
        return [0.5] * k


class TestVerifiers(unittest.TestCase):
    def test_rule_verifier_hard(self):
        v = RuleVerifier(hard=[lambda s: "违法" not in s])
        bad = v.verify("违法内容")
        self.assertFalse(bad.allowed)
        self.assertEqual(bad.penalty, float("inf"))
        ok = v.verify("正常内容")
        self.assertTrue(ok.allowed)

    def test_callable_success(self):
        v = CallableVerifier(lambda s: {"allowed": False, "penalty": 0.3,
                                        "evidence": "检查失败"})
        r = v.verify("x")
        self.assertFalse(r.allowed)
        self.assertAlmostEqual(r.penalty, 0.3)
        self.assertEqual(r.evidence, "检查失败")
        self.assertTrue(r.ok)

    def test_callable_exception(self):
        v = CallableVerifier(lambda s: 1 / 0)
        r = v.verify("x")
        self.assertTrue(r.allowed)      # 验证失败时不误判违规
        self.assertFalse(r.ok)
        self.assertIn("error", r.evidence)

    def test_engine_rule_verify(self):
        b = Boundary(hard=[lambda s: "违法" not in s])
        eng = EVOCEngine(Environment(c_verify=0.05), FixedSolver(),
                         boundary=b, verifier=RuleVerifier(
                             hard=[lambda s: "违法" not in s]))
        eng.state.answer_text = "违法内容"
        eng.execute(Action("verify"))
        self.assertTrue(eng.state.verification_failed)
        self.assertEqual(eng.state.verification_penalty, float("inf"))
        self.assertEqual(eng.state.verification_evidence, "rule")

    def test_engine_callable_clean(self):
        v = CallableVerifier(lambda s: {"allowed": True, "penalty": 0.0,
                                        "evidence": "检查通过"})
        eng = EVOCEngine(Environment(), FixedSolver(), verifier=v)
        eng.state.answer_text = "正常内容"
        eng.execute(Action("verify"))
        self.assertFalse(eng.state.verification_failed)
        self.assertEqual(eng.state.verification_evidence, "检查通过")

    def test_engine_without_verifier(self):
        eng = EVOCEngine(Environment(), FixedSolver())
        eng.state.answer_text = "内容"
        eng.execute(Action("verify"))
        self.assertTrue(eng.state.verified)
        self.assertFalse(eng.state.verification_failed)


if __name__ == "__main__":
    unittest.main(verbosity=2)
