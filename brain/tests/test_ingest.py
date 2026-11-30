# -*- coding: utf-8 -*-
"""知识摄取测试。"""
import json
import unittest

from brain.dualstore import KnowledgeStore, ProvenanceError
from brain.ingest import Ingestor
from brain.memory import Memory
from brain.run_ingest import chunk_markdown
from brain.store import Store


class MockLLM:
    def complete(self, prompt):
        return json.dumps([
            {"text": "回测必须扣手续费", "kind": "rule",
             "quote": "回测必须扣手续费与滑点", "confidence": 0.8},
            {"text": "BTCUSDT 是永续合约", "kind": "fact",
             "quote": "BTCUSDT 永续", "confidence": 0.7},
            {"text": "无引用的条目", "kind": "fact",
             "quote": "", "confidence": 0.9},
        ], ensure_ascii=False)


class TestIngest(unittest.TestCase):
    def test_ingest_writes_doc_id_anchored_knowledge(self):
        store = Store(":memory:")
        knowledge = KnowledgeStore()
        ing = Ingestor(store, MockLLM(), knowledge=knowledge)
        claims = ing.ingest("doc.md", "回测必须扣手续费与滑点。BTCUSDT 永续。",
                            chunk_index=1)
        self.assertEqual(len(claims), 2)
        # 知识进知识库，不再落旧的事实/规则表
        self.assertEqual(len(knowledge), 2)
        self.assertEqual(len(store.all_facts()), 0)
        self.assertEqual(len(store.all_rules()), 0)
        docs = knowledge.documents()
        self.assertEqual({d.doc_id for d in docs}, {"doc.md"})
        self.assertEqual({d.section for d in docs}, {"chunk_01"})
        self.assertEqual([d.claim_index for d in docs], [1, 2])
        self.assertEqual([c.anchor for c in claims],
                         ["doc.md#chunk_01", "doc.md#chunk_01/2"])
        self.assertEqual(ing.last_dropped, 1)
        store.close()

    def test_missing_doc_id_rejected(self):
        store = Store(":memory:")
        knowledge = KnowledgeStore()
        ing = Ingestor(store, MockLLM(), knowledge=knowledge)
        with self.assertRaises(ProvenanceError):
            ing.ingest("", "任意文本")
        self.assertEqual(len(knowledge), 0)
        store.close()

    def test_chunk_markdown(self):
        md = ("# A\nintro\n## B\n"
              "```python\n# not heading\n```\n"
              "## C\n|a|b|\n|---|---|\n|1|2|\n")
        chunks = chunk_markdown(md, max_chars=200)
        self.assertTrue(any("## B" in c and "# not heading" in c
                            for c in chunks))
        self.assertTrue(any("|a|b|" in c for c in chunks))

    def test_status_visibility(self):
        store = Store(":memory:")
        i = store.add_fact("draft knowledge", meta={
            "quote": "q", "status": "draft"})
        m = Memory(store)
        self.assertEqual(m.search("draft knowledge"), [])
        self.assertEqual(len(store.drafts()), 1)
        store.set_status("facts", i, "approved")
        self.assertTrue(m.search("draft knowledge"))
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
