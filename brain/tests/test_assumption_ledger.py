# -*- coding: utf-8 -*-
"""假设账本：只记录「这个答案默认了什么」，不判断失效。"""
import time
import unittest

from brain.assumptions import AssumptionLedger
from brain.consequence import ConsequenceLedger
from brain.core import ExternalBrain
from brain.dualstore import KnowledgeDoc, KnowledgeStore
from brain.retrieval import Hit, RetrievalBundle


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.led = AssumptionLedger()

    def tearDown(self):
        self.led.close()

    def test_record_dict(self):
        n = self.led.record(7, {"env:prod": "默认部署在 prod", "lang:zh": "默认中文"})
        self.assertEqual(n, 2)
        self.assertEqual(len(self.led), 2)
        uses = self.led.for_answer(7)
        self.assertEqual({u.key for u in uses}, {"env:prod", "lang:zh"})
        self.assertEqual(uses[0].answer_id, 7)

    def test_record_iterable(self):
        n = self.led.record(0, [("a", "甲"), ("b", "乙")])
        self.assertEqual(n, 2)
        self.assertEqual(self.led.keys(), ["a", "b"])

    def test_history_by_key(self):
        self.led.record(1, {"k": "第一次"})
        self.led.record(2, {"k": "第二次"})
        hist = self.led.history("k")
        self.assertEqual(len(hist), 2)
        self.assertEqual([h.answer_id for h in hist], [1, 2])

    def test_empty_and_blank(self):
        self.assertEqual(self.led.record(1, {}), 0)
        self.assertEqual(self.led.record(1, None), 0)
        self.assertEqual(self.led.record(1, {"": "空 key", "ok": "有效"}), 1)
        self.assertEqual(len(self.led), 1)

    def test_append_only(self):
        self.led.record(1, {"k": "同一个假设"})
        self.led.record(1, {"k": "同一个假设"})
        self.assertEqual(len(self.led), 2, "同一假设被用两次要留两条")

    def test_no_invalidation_api(self):
        """设计决定：只记录，不判断失效 —— 所以没有 invalidate。"""
        self.assertFalse(hasattr(self.led, "invalidate"))
        self.assertFalse(hasattr(self.led, "stale"))


class TestWiring(unittest.TestCase):
    def test_brain_records_assumptions_with_answer(self):
        k = KnowledgeStore()
        k.ingest(KnowledgeDoc(doc_id="doc_a", section="chunk_01",
                              text="alpha1 beta1 的定义", version="v1",
                              effective_to=None))
        brain = ExternalBrain(":memory:", knowledge_store=k)
        doc = k.documents()[0]
        hit = Hit(store="knowledge", item=doc, score=1.0, needs=("k1",))
        brain.last_bundle = RetrievalBundle(hits=(hit,))

        aid = brain._record_dependencies("t", "答案", assumptions={"env": "假设部署在 prod"})
        self.assertGreater(aid, 0)
        uses = brain.assumption_ledger.for_answer(aid)
        self.assertEqual(len(uses), 1)
        self.assertEqual(uses[0].key, "env")
        self.assertEqual(uses[0].text, "假设部署在 prod")

    def test_assumptions_recorded_even_without_hits(self):
        """没有命中凭据时也要记假设：它就是「我当时默认了什么」。"""
        brain = ExternalBrain(":memory:")
        brain.last_bundle = RetrievalBundle()
        aid = brain._record_dependencies("t", "答案", assumptions={"env": "prod"})
        self.assertEqual(aid, 0)
        self.assertEqual(len(brain.assumption_ledger), 1)
        self.assertEqual(brain.assumption_ledger.for_answer(0)[0].key, "env")


if __name__ == "__main__":
    unittest.main(verbosity=2)
