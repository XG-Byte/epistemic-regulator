# -*- coding: utf-8 -*-
"""EVOC 决策逻辑：覆盖率如何改变 ask / reason 的取舍。

三条硬规则（对应双库检索的三个判据）：
  is_empty    → ask 必须可用（问人），reason 必须被封死（没依据可推）
  is_partial  → reason 必须可用（值得深挖）
  is_complete → 两个动作都封死（没什么可问、也没什么可推）
"""
import unittest

from brain.coverage import CoverageResult
from evoc_engine import Action, Assumption, Environment, EVOCEngine

INF = float("-inf")


class MockSolver:
    def __init__(self, value=0.5):
        self.value = value

    def sample(self, k):
        return [self.value] * k


def make_engine(**env_kw):
    env = Environment(max_asks=1, max_reason=4, lambda_h=0.4, **env_kw)
    eng = EVOCEngine(env, MockSolver())
    eng.state.assumptions = [
        Assumption(text="退款时效", p_fail=0.6, delta_u=1.0,
                   user_can_resolve=True)]
    return eng


class TestCoverageGating(unittest.TestCase):
    def test_legacy_behaviour_without_coverage(self):
        """没注入 coverage 时，一切退回旧行为（不许破坏老调用方）。"""
        eng = make_engine()
        self.assertEqual(eng.evoc(Action("ask")), INF)
        self.assertNotEqual(eng.evoc(Action("reason")), INF)

    def test_empty_coverage_blocks_reason(self):
        eng = make_engine()
        eng.set_coverage(CoverageResult(0, 0, ("refund", "tax")))
        self.assertEqual(eng.evoc(Action("reason")), INF)
        self.assertEqual(eng.evoc(Action("retrieve", k=5)), INF)

    def test_empty_coverage_still_allows_ask_without_scores(self):
        eng = make_engine()
        eng.set_coverage(CoverageResult(0, 0, ("refund",)))
        self.assertEqual(len(eng.state.scores), 0)
        self.assertNotEqual(eng.evoc(Action("ask")), INF)

    def test_partial_coverage_allows_reason(self):
        eng = make_engine()
        eng.set_coverage(CoverageResult(1, 0, ("tax",)))
        self.assertNotEqual(eng.evoc(Action("reason")), INF)

    def test_partial_gap_increases_reason_value(self):
        small, big = make_engine(), make_engine()
        small.set_coverage(CoverageResult(1, 0, ("a",)))
        big.set_coverage(CoverageResult(1, 0, ("a", "b", "c", "d")))
        self.assertGreater(big.evoc(Action("reason")),
                           small.evoc(Action("reason")))

    def test_partial_with_many_gaps_is_worth_reasoning(self):
        """缺口够多时，深挖的期望收益必须转正（否则 Reason 只是摆设）。"""
        eng = make_engine()
        eng.state.scores = [1.0]          # 已经采到顶格，再采样没有收益
        eng.set_coverage(CoverageResult(1, 1, ("a", "b", "c")))
        reason = eng.evoc(Action("reason"))
        self.assertGreater(reason, 0)
        self.assertGreater(reason, eng.evoc(Action("sample", k=3)))

    def test_step_prefers_reason_when_asking_is_closed(self):
        eng = make_engine()
        eng.env.max_asks = 0
        eng.state.scores = [1.0]
        eng.set_coverage(CoverageResult(1, 1, ("a", "b", "c")))
        self.assertEqual(eng.step().kind, "reason")

    def test_complete_coverage_blocks_both(self):
        eng = make_engine()
        eng.set_coverage(CoverageResult(2, 1, ()))
        self.assertEqual(eng.evoc(Action("reason")), INF)
        self.assertEqual(eng.evoc(Action("ask")), INF)


class TestStepBehaviour(unittest.TestCase):
    def test_zero_evidence_first_move_is_ask(self):
        eng = make_engine()
        eng.set_coverage(CoverageResult(0, 0, ("refund",)))
        self.assertEqual(eng.step().kind, "ask")

    def test_zero_evidence_never_reasons(self):
        eng = make_engine()
        eng.set_coverage(CoverageResult(0, 0, ("refund", "tax")))
        for _ in range(4):
            if eng.step().kind == "stop":
                break
        self.assertEqual(eng.state.reasons, 0)


class TestBrainWiring(unittest.TestCase):
    """门面层：每次 think 都应产出 CoverageResult。"""

    def test_think_records_coverage(self):
        from brain.core import ExternalBrain

        brain = ExternalBrain(db_path=":memory:")
        try:
            brain.think("解释机会成本，并说明它在个人理财中的意义。")
            self.assertIsNotNone(brain.last_coverage)
            self.assertTrue(hasattr(brain.last_coverage, "gap"))
            self.assertTrue(brain.last_bundle.provisioned is False)
        finally:
            brain.close()

    def test_gate_activates_once_stores_are_seeded(self):
        from brain.core import ExternalBrain
        from brain.dualstore import MemoryRecord

        brain = ExternalBrain(db_path=":memory:")
        try:
            brain.memory_store.write(MemoryRecord(
                key="seed", content="资金", source="user"))
            self.assertTrue(brain.retriever.provisioned)
        finally:
            brain.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
