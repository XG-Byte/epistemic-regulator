# -*- coding: utf-8 -*-
"""后果账本：答案 -> 凭据的依赖，以及「凭据变了，答案要能被翻出来」。"""
import time
import unittest

from brain.consequence import ConsequenceLedger
from brain.contracts import VerificationResult
from brain.core import ExternalBrain
from brain.dualstore import KnowledgeDoc, KnowledgeStore
from brain.retrieval import Hit, RetrievalBundle
from brain.verify import KnowledgeRefresher


def make_store(text="alpha1 beta1 的定义", expired=True):
    k = KnowledgeStore()
    k.ingest(KnowledgeDoc(
        doc_id="doc_a", section="chunk_01", text=text, version="v1",
        doc_version="2021",
        effective_to=(time.time() - 40 * 86400) if expired else None))
    return k


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.led = ConsequenceLedger()

    def tearDown(self):
        self.led.close()

    def test_record_and_read(self):
        aid = self.led.record("t1", "答案一", ["doc_a#chunk_01"], ["k1"])
        self.assertGreater(aid, 0)
        self.assertEqual(len(self.led), 1)
        rec = self.led.answers()[0]
        self.assertEqual(rec.refs, ("doc_a#chunk_01",))
        self.assertEqual(rec.needs, ("k1",))
        self.assertEqual(rec.status, "fresh")

    def test_dependents(self):
        a = self.led.record("t1", "x", ["doc_a#chunk_01"], ["k1"])
        b = self.led.record("t2", "y", ["doc_b#chunk_01"], ["k2"])
        self.assertEqual(self.led.dependents("doc_a#chunk_01"), [a])
        self.assertEqual(self.led.dependents("doc_b#chunk_01"), [b])
        self.assertEqual(self.led.dependents("nope"), [])

    def test_invalidate_marks_stale(self):
        a = self.led.record("t1", "x", ["doc_a#chunk_01"], ["k1"])
        b = self.led.record("t2", "y", ["doc_b#chunk_01"], ["k2"])
        hit = self.led.invalidate(["doc_a#chunk_01"])
        self.assertEqual(hit, [a])
        self.assertEqual(self.led.status(a), "stale")
        self.assertEqual(self.led.status(b), "fresh")

    def test_invalidate_is_idempotent(self):
        a = self.led.record("t1", "x", ["doc_a#chunk_01"], ["k1"])
        self.led.invalidate(["doc_a#chunk_01"])
        self.assertEqual(self.led.invalidate(["doc_a#chunk_01"]), [a])
        self.assertEqual(len(self.led.stale()), 1, "不该重复登记")

    def test_stale_filter_by_need(self):
        self.led.record("t1", "x", ["doc_a#chunk_01"], ["k1"])
        self.led.record("t2", "y", ["doc_b#chunk_01"], ["k2"])
        self.led.invalidate(["doc_a#chunk_01", "doc_b#chunk_01"])
        self.assertEqual(len(self.led.stale(["k1"])), 1)
        self.assertEqual(len(self.led.stale(["k3"])), 0)

    def test_append_only(self):
        self.led.record("t1", "x", ["r1"], ["k1"])
        self.led.record("t1", "x2", ["r1"], ["k1"])
        self.assertEqual(len(self.led), 2, "同一 ref 重复作答也要留两条")
        self.assertEqual(len(self.led.dependents("r1")), 2)

    def test_empty_refs_are_ignored(self):
        aid = self.led.record("t1", "x", ["", None], ["k1"])
        self.assertGreater(aid, 0)
        self.assertEqual(self.led.answers()[0].refs, ())
        self.assertEqual(self.led.invalidate([""]), [])


class TestWiring(unittest.TestCase):
    def test_record_from_bundle(self):
        """_record_dependencies 从真实 Hit 里抽出 ref/need。"""
        k = make_store(expired=False)
        doc = k.documents()[0]
        brain = ExternalBrain(":memory:", knowledge_store=k)
        hit = Hit(store="knowledge", item=doc, score=1.0, needs=("k1", "k2"))
        brain.last_bundle = RetrievalBundle(hits=(hit,))
        brain._record_dependencies("解释 alpha1", "答案")
        self.assertEqual(len(brain.consequence), 1)
        rec = brain.consequence.answers()[0]
        self.assertEqual(rec.refs, (doc.ref,))
        self.assertEqual(set(rec.needs), {"k1", "k2"})

    def test_empty_bundle_records_nothing(self):
        brain = ExternalBrain(":memory:")
        brain.last_bundle = RetrievalBundle()
        brain._record_dependencies("t", "x")
        self.assertEqual(len(brain.consequence), 0)

    def test_refresh_invalidates_dependent_answer(self):
        """端到端：先答 -> 知识被重验证 -> 那个答案变成 stale。"""
        k = make_store(expired=True)
        led = ConsequenceLedger()
        doc = k.documents()[0]

        class Ext:
            def verify(self, need, ref):
                return VerificationResult(True, "alpha1 beta1 的 2024 版定义", ref,
                                          0.05, "eval", version="2024")

        brain = ExternalBrain(":memory:", knowledge_store=k)
        brain.consequence = led                      # 先换上，再记录（共用同一账本）
        hit = Hit(store="knowledge", item=doc, score=1.0, needs=("k1",))
        brain.last_bundle = RetrievalBundle(hits=(hit,))
        brain._record_dependencies("t", "旧答案")

        self.assertEqual(len(led.stale()), 0)
        KnowledgeRefresher(Ext(), k, ledger=led).verify("alpha1 beta1", doc.ref)
        stale = led.stale()
        self.assertEqual(len(stale), 1, "知识被改写后，依赖它的答案必须被翻出来")
        self.assertEqual(stale[0].text, "旧答案")
        self.assertEqual(stale[0].needs, ("k1",))


if __name__ == "__main__":
    unittest.main(verbosity=2)
