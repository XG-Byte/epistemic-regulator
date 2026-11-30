# -*- coding: utf-8 -*-
"""诊断驱动的动作路由：三种缺口 → 三种偏好动作。

    MISSING  → ask      （库里压根没有，推理是空转）
    EXPIRED  → reason   （有但失效，值得带着旧值重新验证/深挖）
    FILTERED → retrieve （有且有效，只是没过门槛，放宽条件再查）
"""
import time
import unittest

from brain.coverage import CoverageResult, GapKind
from brain.dualstore import KnowledgeDoc, KnowledgeStore, MemoryStore
from brain.retrieval import DualStoreRetriever, Need
from evoc_engine import (Action, Assumption, Environment, EVOCEngine,
                         format_diagnosis, preferred_action)


class MockSolver:
    def sample(self, k):
        return [0.5] * k


class FakeGraph:
    """最小检索图：没有边，retrieve 返回空。"""
    edges = []

    def retrieve(self, query, k):
        return []


def make_engine(graph=None):
    env = Environment(max_asks=1, max_reason=4, max_tool=3,
                      lambda_h=0.4, lambda_c=1.0)
    eng = EVOCEngine(env, MockSolver(), graph=graph)
    eng.state.assumptions = [
        Assumption(text="手续费", p_fail=0.6, delta_u=1.0,
                   user_can_resolve=True)]
    return eng


def bundle_for(needs, knowledge=None, memory=None):
    r = DualStoreRetriever(knowledge or KnowledgeStore(),
                           memory or MemoryStore())
    return r.retrieve(needs)


class TestDiagnosisComputation(unittest.TestCase):
    """先确认检索层把三种缺口判对了。"""

    def test_missing(self):
        b = bundle_for([Need("fee", "手续费")])
        self.assertIs(b.coverage.diagnosis, GapKind.MISSING)
        self.assertEqual(b.coverage.gap, ("fee",))
        self.assertEqual(b.diagnostics["gap_kinds"], {"fee": "missing"})

    def test_expired(self):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(doc_id="old.md", section="chunk_01",
                              text="手续费按万分之三",
                              effective_to=time.time() - 20 * 86400))
        b = bundle_for([Need("fee", "手续费")], knowledge=k)
        self.assertIs(b.coverage.diagnosis, GapKind.EXPIRED)
        self.assertAlmostEqual(b.coverage.severity, 20 / 30, places=2)
        self.assertEqual(b.candidate_but_filtered[0]["reason"], "expired")
        self.assertEqual(b.candidate_but_filtered[0]["ref"],
                         "old.md#chunk_01")

    def test_filtered(self):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(doc_id="doc.md", section="chunk_01",
                              text="发票"))
        b = bundle_for([Need("inv", "增值税普通发票开具流程")], knowledge=k)
        # 只有一个 bigram 撞上：有戏但没过 0.2 的门槛
        self.assertIs(b.coverage.diagnosis, GapKind.FILTERED)
        self.assertEqual(b.candidate_but_filtered[0]["reason"], "low_score")
        self.assertLess(b.candidate_but_filtered[0]["score"], 0.2)

    def test_mixed_gaps_take_expired_first(self):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(doc_id="old.md", section="chunk_01",
                              text="手续费按万分之三",
                              effective_to=time.time() - 5 * 86400))
        b = bundle_for([Need("fee", "手续费"), Need("zzz", "完全无关项")],
                       knowledge=k)
        self.assertIs(b.coverage.diagnosis, GapKind.EXPIRED)


class TestRouting(unittest.TestCase):
    def test_missing_routes_to_ask(self):
        eng = make_engine()
        eng.set_coverage(bundle_for([Need("fee", "手续费")]).coverage)
        self.assertEqual(eng.evoc(Action("reason")), float("-inf"))
        self.assertEqual(eng.evoc(Action("retrieve", k=5)), float("-inf"))
        self.assertEqual(eng.step().kind, "ask")

    def test_expired_routes_to_reason(self):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(doc_id="old.md", section="chunk_01",
                              text="手续费按万分之三",
                              effective_to=time.time() - 20 * 86400))
        eng = make_engine()
        eng.set_coverage(bundle_for([Need("fee", "手续费")], knowledge=k)
                         .coverage)
        reason, tool = eng.evoc(Action("reason")), eng.evoc(Action("tool"))
        self.assertGreater(reason, 0)
        self.assertGreater(reason, tool)      # 深挖优先于单独一次验证
        self.assertEqual(eng.step().kind, "reason")

    def test_filtered_routes_to_retrieve(self):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(doc_id="doc.md", section="chunk_01",
                              text="发票"))
        eng = make_engine(graph=FakeGraph())
        eng.set_coverage(bundle_for([Need("inv", "增值税普通发票开具流程")],
                                    knowledge=k).coverage)
        self.assertEqual(eng.step().kind, "retrieve")

    def test_filtered_without_graph_falls_back_to_reason(self):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(doc_id="doc.md", section="chunk_01",
                              text="发票"))
        eng = make_engine()          # 没有检索图
        eng.set_coverage(bundle_for([Need("inv", "增值税普通发票开具流程")],
                                    knowledge=k).coverage)
        self.assertEqual(eng.step().kind, "reason")

    def test_stale_diagnosis_lowers_ask_priority(self):
        expired = CoverageResult(0, 0, ("fee",), GapKind.EXPIRED, 0.8)
        missing = CoverageResult(0, 0, ("fee",), GapKind.MISSING, 0.0)
        e1, e2 = make_engine(), make_engine()
        e1.set_coverage(expired)
        e2.set_coverage(missing)
        self.assertLess(e1.evoc(Action("ask")), e2.evoc(Action("ask")))

    def test_expired_boost_grows_with_severity(self):
        fresh, stale = make_engine(), make_engine()
        fresh.set_coverage(CoverageResult(0, 0, ("fee",), GapKind.EXPIRED, 0.1))
        stale.set_coverage(CoverageResult(0, 0, ("fee",), GapKind.EXPIRED, 1.0))
        self.assertGreater(stale.evoc(Action("reason")),
                           fresh.evoc(Action("reason")))


class TestTraceLine(unittest.TestCase):
    def test_format(self):
        cov = CoverageResult(0, 0, ("fee",), GapKind.EXPIRED, 0.6)
        self.assertEqual(format_diagnosis(cov),
                         "[诊断] 缺口类型：EXPIRED -> 偏好动作：reason")
        self.assertEqual(preferred_action(cov), "reason")

    def test_three_lines(self):
        cases = [(GapKind.MISSING, "ask"),
                 (GapKind.EXPIRED, "reason"),
                 (GapKind.FILTERED, "retrieve")]
        for kind, action in cases:
            line = format_diagnosis(CoverageResult(0, 0, ("x",), kind))
            self.assertIn(kind.value.upper(), line)
            self.assertIn("偏好动作：%s" % action, line)

    def test_no_gap_prints_nothing(self):
        self.assertEqual(format_diagnosis(CoverageResult(1, 0, ())), "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
