# -*- coding: utf-8 -*-
"""EVOC 引擎的单元测试（stdlib unittest）。"""
import random
import unittest

from evoc_engine import (
    Action, Assumption, Environment, EVOCEngine, expected_max, _beta_params,
    DictKnowledge, SessionMemory, InMemoryFeedback,
)


class FixedSolver:
    def __init__(self, values):
        self.values = list(values)
        self.i = 0

    def sample(self, k):
        out = []
        for _ in range(k):
            out.append(self.values[self.i % len(self.values)])
            self.i += 1
        return out


class TestEVOCEngine(unittest.TestCase):
    def setUp(self):
        random.seed(0)
        self.env = Environment(
            max_samples=2, max_asks=1, max_reason=1, max_tool=1,
            lambda_h=1.0, c_sample=0.01, c_reason=0.02, c_tool=0.01,
        )
        self.eng = EVOCEngine(self.env, FixedSolver([0.5, 0.6]))

    def kinds(self):
        return {a.kind for a in self.eng.candidates()}

    # --- ask 门槛 ---

    def test_ask_blocked_before_evidence(self):
        self.eng.state.assumptions = [Assumption("a", 0.5, 0.5, True)]
        self.assertNotIn("ask", self.kinds())
        self.assertEqual(self.eng.evoc(Action("ask")), float("-inf"))

    def test_ask_available_after_evidence(self):
        self.eng.state.scores = [0.5]
        self.eng.state.assumptions = [Assumption("a", 0.5, 0.5, True)]
        self.assertIn("ask", self.kinds())
        self.assertGreater(self.eng.evoc(Action("ask")), float("-inf"))

    def test_ask_limit(self):
        self.eng.state.scores = [0.5]
        self.eng.state.assumptions = [Assumption("a", 0.5, 0.5, True)]
        self.eng.state.asked = 1
        self.assertNotIn("ask", self.kinds())
        self.assertEqual(self.eng.evoc(Action("ask")), float("-inf"))

    # --- 预算耗尽 ---

    def test_sample_budget(self):
        self.eng.state.scores = [0.5, 0.6]
        self.assertNotIn("sample", self.kinds())
        self.assertEqual(self.eng.evoc(Action("sample", k=3)), float("-inf"))

    def test_reason_budget(self):
        self.eng.state.reasons = 1
        self.assertNotIn("reason", self.kinds())
        self.assertEqual(self.eng.evoc(Action("reason")), float("-inf"))

    def test_tool_budget(self):
        self.eng.state.tools = 1
        self.assertNotIn("tool", self.kinds())
        self.assertEqual(self.eng.evoc(Action("tool")), float("-inf"))

    # --- 停止 ---

    def test_all_negative_stops(self):
        env = Environment(lambda_h=100, c_sample=100, c_reason=100, c_tool=100)
        eng = EVOCEngine(env, FixedSolver([0.5]))
        eng.state.scores = [0.5]
        self.assertEqual(eng.step().kind, "stop")

    # --- 基线 ---

    def test_run_seeds_baseline(self):
        eng = EVOCEngine(self.env, FixedSolver([0.5]))
        eng.run()
        self.assertGreaterEqual(len(eng.state.scores), 1)

    # --- E[max] 单调 ---

    def test_expected_max_monotonic(self):
        random.seed(0)
        one = expected_max([0.5], 1)
        four = expected_max([0.5], 4)
        self.assertLessEqual(one, four)

    def test_expected_max_k1_is_mean(self):
        random.seed(0)
        self.assertAlmostEqual(expected_max([0.5], 1), 0.5, places=2)

    # --- Beta 参数 ---

    def test_beta_params_positive(self):
        a, b = _beta_params([0.5])
        self.assertGreater(a, 0)
        self.assertGreater(b, 0)
        self.assertGreater(a / (a + b), 0)
        self.assertLess(a / (a + b), 1)

    def test_beta_params_many(self):
        a, b = _beta_params([0.1, 0.9, 0.5, 0.3])
        self.assertGreater(a, 0)
        self.assertGreater(b, 0)

    # --- 分支输出 ---

    def test_branch_output(self):
        env = Environment(output="branch", max_samples=1, max_reason=0, max_tool=0)
        ans = RecordingAnswerer()
        eng = EVOCEngine(env, FixedSolver([0.5]), answerer=ans)
        eng.run()
        self.assertTrue(ans.branch)

    def test_single_output(self):
        env = Environment(output="single", max_samples=1, max_reason=0, max_tool=0)
        ans = RecordingAnswerer()
        eng = EVOCEngine(env, FixedSolver([0.5]), answerer=ans)
        eng.run()
        self.assertFalse(ans.branch)

    # --- 终止与预算 ---

    def test_run_respects_budgets(self):
        env = Environment(max_samples=3, max_asks=1, max_reason=1, max_tool=1,
                          lambda_h=0.1, c_sample=0.01, c_reason=0.02, c_tool=0.01)
        eng = EVOCEngine(env, FixedSolver([0.5]))
        eng.state.assumptions = [Assumption("a", 0.5, 0.5, True)]
        eng.run()
        self.assertLessEqual(len(eng.state.scores), env.max_samples)
        self.assertLessEqual(eng.state.reasons, env.max_reason)
        self.assertLessEqual(eng.state.tools, env.max_tool)
        self.assertLessEqual(eng.state.asked, env.max_asks)


class RecordingAnswerer:
    def __init__(self):
        self.branch = None
        self.state = None

    def answer(self, state, branch):
        self.state = state
        self.branch = branch
        return "ok"


class FixedElicitor:
    def __init__(self, assumptions):
        self.assumptions = assumptions
        self.calls = 0

    def elicit(self, task):
        self.calls += 1
        return list(self.assumptions)


class TestIntegration(unittest.TestCase):
    def setUp(self):
        random.seed(0)
        self.env = Environment(max_samples=2, max_asks=1, max_reason=0, max_tool=0,
                               lambda_h=0.1, c_sample=0.01)
        self.assumptions = [Assumption("a", 0.5, 0.5, True)]

    def test_full_chain(self):
        ans = RecordingAnswerer()
        elic = FixedElicitor(self.assumptions)
        eng = EVOCEngine(self.env, FixedSolver([0.5]), elicitor=elic, answerer=ans)
        eng.run()
        self.assertEqual(elic.calls, 1)
        self.assertGreaterEqual(len(eng.state.scores), 1)
        self.assertIsNotNone(ans.branch)
        self.assertIsNotNone(ans.state)
        self.assertLessEqual(eng.state.asked, 1)

    def test_elicitor_skipped_when_assumptions_exist(self):
        ans = RecordingAnswerer()
        elic = FixedElicitor(self.assumptions)
        eng = EVOCEngine(self.env, FixedSolver([0.5]), elicitor=elic, answerer=ans)
        eng.state.assumptions = list(self.assumptions)
        eng.run()
        self.assertEqual(elic.calls, 0)

    def test_ask_when_cheap(self):
        eng = EVOCEngine(self.env, FixedSolver([0.5]))
        eng.state.assumptions = list(self.assumptions)
        eng.run()
        self.assertEqual(eng.state.asked, 1)

    def test_no_ask_when_expensive(self):
        env = Environment(max_samples=2, max_asks=1, max_reason=0, max_tool=0,
                          lambda_h=10.0)
        eng = EVOCEngine(env, FixedSolver([0.5]))
        eng.state.assumptions = list(self.assumptions)
        eng.run()
        self.assertEqual(eng.state.asked, 0)

    def test_answerer_receives_state(self):
        ans = RecordingAnswerer()
        eng = EVOCEngine(self.env, FixedSolver([0.5]), answerer=ans)
        eng.run()
        self.assertGreaterEqual(len(ans.state.scores), 1)


class TestAdapters(unittest.TestCase):
    def test_knowledge_lookup(self):
        kb = DictKnowledge({"四面": ["默认四面围"], "增加到": ["终值"]})
        self.assertEqual(kb.lookup("菜地四面都围"), ["默认四面围"])
        self.assertEqual(kb.lookup("无关"), [])

    def test_session_memory(self):
        m = SessionMemory()
        m.set("k", 42)
        self.assertEqual(m.get("k"), 42)
        self.assertIsNone(m.get("missing"))

    def test_feedback_summary(self):
        f = InMemoryFeedback()
        f.record("a", 1.0)
        f.record("b", 0.0)
        s = f.summary()
        self.assertEqual(s["n"], 2)
        self.assertAlmostEqual(s["mean"], 0.5)

    def test_knowledge_reduces_ask_evoc(self):
        env = Environment(lambda_h=0.0)
        a = Assumption("四面都围", p_fail=0.5, delta_u=0.5, user_can_resolve=True)

        e1 = EVOCEngine(env, FixedSolver([0.5]))
        e1.state.scores = [0.5]
        e1.state.assumptions = [a]
        self.assertAlmostEqual(e1.evoc(Action("ask")), 0.25)

        e2 = EVOCEngine(env, FixedSolver([0.5]),
                        knowledge=DictKnowledge({"四面": ["默认四面围"]}))
        e2.state.scores = [0.5]
        e2.state.assumptions = [a]
        self.assertAlmostEqual(e2.evoc(Action("ask")), 0.125)

    def test_run_records_feedback_and_memory(self):
        env = Environment(max_samples=1, max_reason=0, max_tool=0)
        fb = InMemoryFeedback()
        mem = SessionMemory()
        eng = EVOCEngine(env, FixedSolver([0.5]), memory=mem, feedback=fb)
        eng.run()
        self.assertEqual(fb.summary()["n"], 1)
        self.assertIsNotNone(mem.get("last_best_score"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
