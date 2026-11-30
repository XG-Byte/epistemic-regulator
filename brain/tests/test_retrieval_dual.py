# -*- coding: utf-8 -*-
"""CoverageResult 与双库检索测试。"""
import unittest

from brain.coverage import CoverageResult, compute_coverage
from brain.dualstore import KnowledgeDoc, KnowledgeStore, MemoryRecord, MemoryStore
from brain.retrieval import DualStoreRetriever, Need


class TestCoverageResult(unittest.TestCase):
    def test_complete_when_gap_empty(self):
        c = compute_coverage(["a", "b"], ["a", "b"], [])
        self.assertEqual(c.knowledge_hit, 2)
        self.assertEqual(c.memory_hit, 0)
        self.assertEqual(c.gap, ())
        self.assertTrue(c.is_complete)
        self.assertFalse(c.is_empty)
        self.assertFalse(c.is_partial)

    def test_empty_when_nothing_hit(self):
        c = compute_coverage(["a", "b"])
        self.assertTrue(c.is_empty)
        self.assertEqual(c.gap, ("a", "b"))
        self.assertFalse(c.is_complete)

    def test_partial_and_counts_are_per_need(self):
        c = compute_coverage(["a", "b", "c"], ["a"], ["a", "b"])
        self.assertEqual(c.knowledge_hit, 1)
        self.assertEqual(c.memory_hit, 2)
        self.assertEqual(c.gap, ("c",))
        self.assertTrue(c.is_partial)

    def test_gap_keeps_need_order_and_dedupes(self):
        c = compute_coverage(["x", "y", "x"], ["y"])
        self.assertEqual(c.gap, ("x",))

    def test_knowledge_only_and_memory_only(self):
        self.assertTrue(compute_coverage(["a"], ["a"]).knowledge_only)
        self.assertTrue(compute_coverage(["a"], [], ["a"]).memory_only)

    def test_as_dict(self):
        c = CoverageResult(1, 2, ["g"])
        self.assertEqual(c.as_dict(),
                         {"knowledge_hit": 1, "memory_hit": 2, "gap": ["g"],
                          "diagnosis": "none", "severity": 0.0})

    def test_negative_rejected(self):
        with self.assertRaises(ValueError):
            CoverageResult(-1, 0)


class TestDualStoreRetriever(unittest.TestCase):
    def setUp(self):
        self.knowledge = KnowledgeStore()
        self.memory = MemoryStore()
        self.retriever = DualStoreRetriever(self.knowledge, self.memory)

    def test_not_provisioned_on_empty(self):
        self.assertFalse(self.retriever.provisioned)
        bundle = self.retriever.retrieve([Need("k", "退款时效")])
        self.assertFalse(bundle.provisioned)
        self.assertTrue(bundle.coverage.is_empty)

    def test_hits_are_tagged_by_store(self):
        self.knowledge.ingest(KnowledgeDoc(
            doc_id="D-1", section="§4.2", text="退款时效：7 天无理由",
            answers=("refund",)))
        self.memory.write(MemoryRecord(
            key="m1", content="退款时效 15 天（用户口头确认）",
            source="user:chat", answers=("refund",)))
        bundle = self.retriever.retrieve([Need("refund", "退款时效")])
        self.assertTrue(bundle.provisioned)
        self.assertEqual(len(bundle.knowledge_hits), 1)
        self.assertEqual(len(bundle.memory_hits), 1)
        self.assertEqual(bundle.coverage.knowledge_hit, 1)
        self.assertEqual(bundle.coverage.memory_hit, 1)
        self.assertEqual(bundle.coverage.gap, ())

    def test_gap_when_only_one_store_answers(self):
        self.memory.write(MemoryRecord(
            key="m1", content="退款时效 15 天", source="user:chat",
            answers=("refund",)))
        bundle = self.retriever.retrieve(
            [Need("refund", "退款时效"), Need("tax", "税率")])
        self.assertEqual(bundle.coverage.knowledge_hit, 0)
        self.assertEqual(bundle.coverage.memory_hit, 1)
        self.assertEqual(bundle.coverage.gap, ("tax",))
        self.assertTrue(bundle.coverage.memory_only)
        self.assertTrue(bundle.coverage.is_partial)

    def test_similarity_match_without_answer_tags(self):
        """迁移进来的旧事实没有 answers 标签，靠文本相似度命中。"""
        self.memory.write(MemoryRecord(
            key="legacy-1", content="退款时效是七天，超过要审批",
            source="user", kind="semantic"))
        bundle = self.retriever.retrieve([Need("refund", "退款时效")])
        self.assertEqual(bundle.coverage.memory_hit, 1)

    def test_expired_knowledge_is_not_a_hit(self):
        self.knowledge.ingest(KnowledgeDoc(
            doc_id="D-1", section="§1", text="退款时效：7 天",
            answers=("refund",), effective_to=1.0))
        bundle = self.retriever.retrieve([Need("refund", "退款时效")])
        self.assertEqual(bundle.coverage.knowledge_hit, 0)
        self.assertEqual(bundle.coverage.gap, ("refund",))

    def test_evidence_shape_is_backward_compatible(self):
        self.knowledge.ingest(KnowledgeDoc(
            doc_id="D-1", section="§1", text="退款时效：7 天",
            answers=("refund",)))
        ev = self.retriever.retrieve([Need("refund", "退款时效")]).evidence()
        self.assertEqual(ev[0]["id"], "D-1")
        self.assertEqual(ev[0]["store"], "knowledge")
        for k in ("text", "source", "kind"):
            self.assertIn(k, ev[0])

    def test_needs_from_constraints(self):
        class C:
            def __init__(self, key, text):
                self.key, self.text, self.dimension = key, text, ""

        needs = Need.from_constraints([C("a", "甲"), C("a", "甲"), C("", "乙")])
        self.assertEqual([n.key for n in needs], ["a", "乙"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

