# -*- coding: utf-8 -*-
"""来源可靠性：用「后来被推翻」这个独立信号，而不是模型自评。

设计约束（刻意的）：
  * 事件只追加，分数不落库 —— 分数是聚合读出来的，可回溯；
  * 不参与任何阈值 —— 先只读，避免静默漂移；
  * 信号独立 —— 只来自 ConsequenceLedger 的失效判定，不来自模型自己的输出。
"""
import unittest

from brain.consequence import (MIN_USED, ConsequenceLedger, SourceStat,
                               _source_of, summarize_reliability)


class TestSourceOf(unittest.TestCase):
    def test_with_anchor(self):
        self.assertEqual(_source_of("doc_a#chunk_01"), "doc_a")
        self.assertEqual(_source_of("doc_a#chunk_01/2"), "doc_a")

    def test_without_anchor(self):
        self.assertEqual(_source_of("mem:policy"), "mem:policy")
        self.assertEqual(_source_of(""), "")


class TestSourceEvents(unittest.TestCase):
    def setUp(self):
        self.led = ConsequenceLedger()

    def tearDown(self):
        self.led.close()

    def test_invalidate_records_event(self):
        self.led.record("t1", "答案", ["doc_a#chunk_01"], ["k1"])
        self.led.invalidate(["doc_a#chunk_01"])
        events = self.led.source_events()
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["source"], "doc_a")
        self.assertEqual(events[0]["kind"], "invalidated")
        self.assertEqual(events[0]["ref"], "doc_a#chunk_01")

    def test_empty_ref_records_nothing(self):
        self.led.record("t1", "x", ["doc_a#chunk_01"], ["k1"])
        self.led.invalidate(["", None])
        self.assertEqual(self.led.source_events(), [])

    def test_append_only(self):
        self.led.record("t1", "x", ["doc_a#chunk_01"], ["k1"])
        self.led.invalidate(["doc_a#chunk_01"])
        self.led.invalidate(["doc_a#chunk_01"])
        self.assertEqual(len(self.led.source_events()), 2, "两次变更留两条事件")

    def test_manual_event(self):
        self.led.record_source_event("doc_b", "confirmed", "doc_b#chunk_01")
        ev = self.led.source_events("doc_b")
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["kind"], "confirmed")


class TestReliability(unittest.TestCase):
    def setUp(self):
        self.led = ConsequenceLedger()

    def tearDown(self):
        self.led.close()

    def _use(self, ref, n=1):
        for i in range(n):
            self.led.record("t%d" % i, "a", [ref], ["k"])

    def test_no_events_means_full_score(self):
        self._use("doc_a#chunk_01", 3)
        stats = {s.source: s for s in self.led.source_reliability()}
        self.assertEqual(stats["doc_a"].used, 3)
        self.assertEqual(stats["doc_a"].invalidated, 0)
        self.assertAlmostEqual(stats["doc_a"].score, 1.0)

    def test_invalidations_lower_score(self):
        self._use("doc_a#chunk_01", 4)
        self.led.invalidate(["doc_a#chunk_01"])
        self.led.invalidate(["doc_a#chunk_01"])
        st = {s.source: s for s in self.led.source_reliability()}["doc_a"]
        self.assertEqual(st.used, 4)
        self.assertEqual(st.invalidated, 2)
        self.assertAlmostEqual(st.score, 0.5, places=4)

    def test_score_never_negative(self):
        self._use("doc_a#chunk_01", 1)
        for _ in range(3):
            self.led.invalidate(["doc_a#chunk_01"])
        st = self.led.source_reliability()[0]
        self.assertGreaterEqual(st.score, 0.0)

    def test_two_sources_ranked_independently(self):
        self._use("doc_old#chunk_01", 2)
        self._use("doc_new#chunk_01", 2)
        self.led.invalidate(["doc_old#chunk_01", "doc_old#chunk_01"])
        stats = {s.source: s for s in self.led.source_reliability()}
        self.assertLess(stats["doc_old"].score, stats["doc_new"].score)

    def test_returns_dataclass(self):
        self._use("doc_a#chunk_01")
        self.assertIsInstance(self.led.source_reliability()[0], SourceStat)


class TestSnapshot(unittest.TestCase):
    def _stat(self, source, used, score):
        return SourceStat(source=source, used=used, invalidated=0, score=score)

    def test_empty(self):
        snap = summarize_reliability([])
        self.assertEqual(snap["sources"], 0)
        self.assertEqual(snap["verdict"], "没有任何来源数据")

    def test_sample_too_small(self):
        snap = summarize_reliability([self._stat("a", 2, 0.5),
                                      self._stat("b", 3, 0.9)])
        self.assertEqual(snap["usable"], 0)
        self.assertIn("样本不足", snap["verdict"])

    def test_all_perfect(self):
        snap = summarize_reliability([self._stat("a", 20, 1.0),
                                      self._stat("b", 20, 1.0)])
        self.assertEqual(snap["min"], 1.0)
        self.assertIn("全部满分", snap["verdict"])

    def test_significant_difference(self):
        snap = summarize_reliability([self._stat("old", 20, 0.4),
                                      self._stat("new", 20, 1.0)])
        self.assertAlmostEqual(snap["mean"], 0.7, places=4)
        self.assertGreater(snap["stdev"], 0.05)
        self.assertIn("显著差异", snap["verdict"])
        self.assertEqual(snap["lowest"][0]["source"], "old")

    def test_lowest_capped_at_five(self):
        stats = [self._stat("s%d" % i, 20, 1.0 - i * 0.01) for i in range(9)]
        snap = summarize_reliability(stats)
        self.assertEqual(len(snap["lowest"]), 5)

    def test_min_used_is_a_parameter(self):
        stats = [self._stat("a", 3, 0.5)]
        self.assertIn("样本不足", summarize_reliability(stats)["verdict"])
        self.assertEqual(summarize_reliability(stats, min_used=3)["usable"], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
