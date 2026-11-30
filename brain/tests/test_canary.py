# -*- coding: utf-8 -*-
"""Canary task/terminal 口径测试。"""
import unittest

from brain.canary import Canary
from brain.policy_store import PolicyStore
from brain.store import Store


def setup():
    store = Store(":memory:")
    ps = PolicyStore(store)
    ps.put("k", {"score": 0.5}, "active")
    v2 = ps.put("k", {"score": 0.8}, "candidate")
    return store, ps, v2


def finish_task(canary, task_id, arm, score=1.0):
    canary.begin(task_id, arm)
    canary.finish(task_id, score)


class TestCanary(unittest.TestCase):
    def test_upsert_terminal(self):
        store, ps, v2 = setup()
        canary = Canary(store, ps, "k", v2, fraction=1.0, min_samples=1)
        canary.begin("t1")
        canary.ask("t1")
        canary.finish("t1", 1.0)
        rows = store.canary_tasks("k")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["task_id"], "t1")
        self.assertEqual(rows[0]["status"], "terminal")
        self.assertEqual(rows[0]["asks"], 1)
        store.close()

    def test_abandoned_not_in_mean_but_in_dangling(self):
        store, ps, v2 = setup()
        canary = Canary(store, ps, "k", v2, fraction=1.0,
                        min_samples=1, abandon_after=0)
        canary.begin("t2")
        canary.ask("t2")
        canary.sweep()
        row = store.canary_task("t2")
        self.assertEqual(row["status"], "abandoned")
        stats = canary.stats("candidate")
        self.assertEqual(stats["n"], 0)
        self.assertAlmostEqual(stats["dangling"], 1.0)
        store.close()

    def test_low_closure_blocks_promotion(self):
        store, ps, v2 = setup()
        canary = Canary(store, ps, "k", v2, fraction=1.0,
                        min_samples=2, abandon_after=0)
        finish_task(canary, "a1", "active")
        finish_task(canary, "a2", "active")
        finish_task(canary, "c1", "candidate")
        finish_task(canary, "c2", "candidate")
        for i in range(8):
            canary.begin("c-abandon%d" % i, "candidate")
            canary.ask("c-abandon%d" % i)
        canary.sweep()
        self.assertEqual(canary.evaluate(), "held")
        self.assertEqual(ps.active("k")["score"], 0.5)
        store.close()

    def test_promote_terminal(self):
        store, ps, v2 = setup()
        canary = Canary(store, ps, "k", v2, fraction=1.0, min_samples=2)
        finish_task(canary, "a1", "active", 0.5)
        finish_task(canary, "a2", "active", 0.5)
        finish_task(canary, "c1", "candidate", 1.0)
        finish_task(canary, "c2", "candidate", 1.0)
        self.assertEqual(canary.evaluate(), "promoted")
        self.assertEqual(ps.active("k")["score"], 0.8)
        store.close()

    def test_user_sentinel_holds_and_never_auto_recovers(self):
        store, ps, v2 = setup()
        canary = Canary(store, ps, "k", v2, fraction=1.0,
                        min_samples=5, user_min=5)
        for i in range(6):
            finish_task(canary, "a%d" % i, "active", 1.0)
            canary.user_score("a%d" % i, 1.0)
        for i in range(6):
            finish_task(canary, "c%d" % i, "candidate", 1.0)
            canary.user_score("c%d" % i, 0.0)
        self.assertEqual(canary.evaluate(), "hold_for_review")

        for i in range(6):
            canary.user_score("c%d" % i, 1.0)
        self.assertEqual(canary.evaluate(), "hold_for_review")

        canary.release_hold()
        self.assertEqual(canary.evaluate(), "promoted")
        store.close()

    def test_route(self):
        store, ps, v2 = setup()
        self.assertEqual(Canary(store, ps, "k", v2, fraction=0).route("x"),
                         "active")
        self.assertEqual(Canary(store, ps, "k", v2, fraction=1).route("x"),
                         "candidate")
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
