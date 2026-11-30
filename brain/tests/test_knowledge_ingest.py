# -*- coding: utf-8 -*-
"""摄取 → 知识库 → 检索 的端到端测试。

覆盖这次的改造点：
  1. doc_id 必填且强制校验（空串在调 LLM 之前就被拒）；
  2. 段落锚点 doc_id#chunk_NN，段内多条用 claim_index 区分；
  3. 数据真的落进 KnowledgeStore，并能被 DualStoreRetriever 查出来；
  4. 重复摄取幂等；
  5. candidate_but_filtered 诊断钩子。
"""
import json
import unittest

from brain.dualstore import (KnowledgeDoc, KnowledgeStore, MemoryStore,
                             ProvenanceError)
from brain.ingest import Ingestor
from brain.retrieval import DualStoreRetriever, Need
from brain.store import Store


class MockLLM:
    def __init__(self, payload=None):
        self.payload = payload or [
            {"text": "回测必须扣手续费与滑点", "kind": "rule",
             "quote": "回测必须扣手续费与滑点", "confidence": 0.8},
            {"text": "滑点按万分之三估算", "kind": "fact",
             "quote": "滑点按万分之三", "confidence": 0.7},
        ]
        self.calls = 0

    def complete(self, prompt):
        self.calls += 1
        return json.dumps(self.payload, ensure_ascii=False)


TEXT = "回测必须扣手续费与滑点。滑点按万分之三。"


def make():
    store = Store(":memory:")
    knowledge = KnowledgeStore()
    llm = MockLLM()
    ing = Ingestor(store, llm, knowledge=knowledge)
    return store, knowledge, llm, ing


class TestDocIdContract(unittest.TestCase):
    def test_empty_doc_id_rejected_before_llm(self):
        store, knowledge, llm, ing = make()
        try:
            with self.assertRaises(ProvenanceError):
                ing.ingest("", TEXT)
            with self.assertRaises(ProvenanceError):
                ing.ingest("   ", TEXT)
            self.assertEqual(len(knowledge), 0)
            self.assertEqual(llm.calls, 0, "拒绝入库前不该花 LLM 的钱")
        finally:
            store.close()

    def test_doc_id_is_trimmed(self):
        store, knowledge, _, ing = make()
        try:
            ing.ingest("  docs/a.md  ", TEXT)
            self.assertEqual(knowledge.documents()[0].doc_id, "docs/a.md")
        finally:
            store.close()


class TestAnchors(unittest.TestCase):
    def test_chunk_anchor_and_claim_index(self):
        store, knowledge, _, ing = make()
        try:
            claims = ing.ingest("docs/a.md", TEXT, chunk_index=3)
            docs = knowledge.documents()
            self.assertEqual(len(docs), 2)
            self.assertEqual({d.section for d in docs}, {"chunk_03"})
            self.assertEqual({d.anchor for d in docs}, {"docs/a.md#chunk_03"})
            self.assertEqual([d.claim_index for d in docs], [1, 2])
            self.assertEqual([c.anchor for c in claims],
                             ["docs/a.md#chunk_03", "docs/a.md#chunk_03/2"])
            self.assertEqual([d.ref for d in docs],
                             ["docs/a.md#chunk_03", "docs/a.md#chunk_03/2"])
        finally:
            store.close()

    def test_different_chunks_do_not_collide(self):
        store, knowledge, _, ing = make()
        try:
            ing.ingest("docs/a.md", TEXT, chunk_index=1)
            ing.ingest("docs/a.md", TEXT, chunk_index=2)
            self.assertEqual(len(knowledge), 4)
            self.assertEqual({d.section for d in knowledge.documents()},
                             {"chunk_01", "chunk_02"})
        finally:
            store.close()

    def test_reingest_is_idempotent(self):
        store, knowledge, _, ing = make()
        try:
            ing.ingest("docs/a.md", TEXT, chunk_index=1)
            ing.ingest("docs/a.md", TEXT, chunk_index=1)
            self.assertEqual(len(knowledge), 2)
            self.assertEqual(ing.last_duplicate, 2)
        finally:
            store.close()

    def test_new_version_is_kept_next_to_old(self):
        store, knowledge, _, ing = make()
        try:
            ing.ingest("docs/a.md", TEXT, chunk_index=1, version="v1")
            ing.ingest("docs/a.md", TEXT, chunk_index=1, version="v2")
            self.assertEqual(len(knowledge), 4)
            self.assertEqual({d.version for d in knowledge.documents()},
                             {"v1", "v2"})
        finally:
            store.close()


class TestIngestToRetrieval(unittest.TestCase):
    def test_ingested_knowledge_is_retrievable(self):
        store, knowledge, _, ing = make()
        try:
            ing.ingest("docs/a.md", TEXT, chunk_index=2)
            r = DualStoreRetriever(knowledge, MemoryStore())
            bundle = r.retrieve([Need("fee", "回测手续费"),
                                 Need("slip", "滑点")])
            self.assertEqual(bundle.coverage.knowledge_hit, 2)
            self.assertEqual(bundle.coverage.memory_hit, 0)
            self.assertEqual(bundle.coverage.gap, ())
            self.assertTrue(bundle.provisioned)
            ev = bundle.evidence()
            self.assertEqual({e["store"] for e in ev}, {"knowledge"})
            self.assertTrue(ev[0]["ref"].startswith("docs/a.md#chunk_02"))
            self.assertEqual(ev[0]["id"], "docs/a.md")
        finally:
            store.close()

    def test_partial_coverage_when_only_one_need_matches(self):
        store, knowledge, _, ing = make()
        try:
            ing.ingest("docs/a.md", TEXT, chunk_index=1)
            bundle = DualStoreRetriever(knowledge, MemoryStore()).retrieve(
                [Need("fee", "回测手续费"), Need("tax", "增值税税率")])
            self.assertEqual(bundle.coverage.knowledge_hit, 1)
            self.assertEqual(bundle.coverage.gap, ("tax",))
            self.assertTrue(bundle.coverage.is_partial)
        finally:
            store.close()

    def test_expired_candidate_is_flagged(self):
        """字面命中过、但过期被丢弃 → 记 candidate_but_filtered。"""
        store = Store(":memory:")
        knowledge = KnowledgeStore()
        try:
            knowledge.ingest(KnowledgeDoc(
                doc_id="old.md", section="chunk_01",
                text="回测必须扣手续费与滑点", effective_to=1.0))
            bundle = DualStoreRetriever(knowledge, MemoryStore()).retrieve(
                [Need("fee", "回测手续费")])
            self.assertTrue(bundle.coverage.is_empty)      # 过期不算命中
            flagged = bundle.candidate_but_filtered
            self.assertEqual(len(flagged), 1)
            self.assertEqual(flagged[0]["store"], "knowledge")
            self.assertEqual(flagged[0]["reason"], "expired")
            self.assertEqual(flagged[0]["ref"], "old.md#chunk_01")
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

