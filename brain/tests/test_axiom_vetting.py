# -*- coding: utf-8 -*-
"""公理提案验证门测试。"""
import unittest

from brain.axiom_vetting import AxiomProposal, AxiomVetter
from brain.metacognition import MetaCognition, MetaRule
from brain.store import Store


class FakeLLM:
    def complete(self, prompt):
        return '["失业断现金流", "医疗急用", "高息负债"]'


class TestAxiomVetting(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.meta = MetaCognition(self.store)

    def tearDown(self):
        self.store.close()

    def test_vague_rejected(self):
        p = AxiomProposal("p1", "所有情况都必须优先存钱")
        result = AxiomVetter(self.meta).review(p)
        self.assertEqual(result.verdict, "rejected")

    def test_contradiction_rejected(self):
        existing = MetaRule("save", "在收入稳定时必须优先存钱", "axiom",
                            scope=["finance"], evidence=["e1", "e2"],
                            check="assert save", status="active")
        self.meta.rules.append(existing)
        self.meta._persist(existing, "active")

        p = AxiomProposal("p2", "在收入稳定时不得优先存钱",
                          domains=["finance"])
        result = AxiomVetter(self.meta).review(p)
        self.assertEqual(result.verdict, "rejected")
        self.assertTrue(result.contradictions)

    def test_counterexample_needs_human(self):
        p = AxiomProposal("p3", "在应急金未覆盖 6 个月前，优先存钱")
        result = AxiomVetter(self.meta, llm=FakeLLM()).review(p)
        self.assertEqual(result.verdict, "needs_human")
        self.assertTrue(result.counterexamples)

    def test_ready_requires_human_and_commits_candidate(self):
        p = AxiomProposal("p4", "在应急金未覆盖 6 个月前，优先存钱",
                          domains=["finance"], rationale="风险缓冲")
        vetter = AxiomVetter(
            self.meta, impact_runner=lambda _: {"with": 0.8,
                                                "without": 0.8})
        result = vetter.review(p)
        self.assertEqual(result.verdict, "ready")

        ok, _ = vetter.commit(p, result, human=False)
        self.assertFalse(ok)
        ok, _ = vetter.commit(p, result, human=True)
        self.assertTrue(ok)
        self.assertEqual(self.meta.get("p4").status, "candidate")

    def test_negative_impact_rejected(self):
        p = AxiomProposal("p5", "在应急金未覆盖 6 个月前，优先存钱")
        vetter = AxiomVetter(
            self.meta, impact_runner=lambda _: {"with": 0.5,
                                                "without": 0.8})
        self.assertEqual(vetter.review(p).verdict, "rejected")


if __name__ == "__main__":
    unittest.main(verbosity=2)
