# -*- coding: utf-8 -*-
"""定时评估 Runner 测试。"""
import unittest

from brain.eval_runner import EvalRunner
from brain.policy_store import PolicyStore
from brain.seed_eval_tasks import seed_tasks
from brain.store import Store


def runner(task, policy):
    return {"score": policy.get("score", 0.0), "cost": 1.0}


class TestEvalRunner(unittest.TestCase):
    def _seed(self, store):
        store.add_eval_task("t1", "task one", "expected")
        store.add_eval_task("t2", "task two", "expected")

    def test_promote_on_pass(self):
        store = Store(":memory:")
        self._seed(store)
        ps = PolicyStore(store)
        ps.put("evoc_priors", {"score": 0.5}, "active")
        ps.put("evoc_priors", {"score": 0.8}, "candidate")

        out = EvalRunner(store, runner).run_once()
        self.assertEqual(out["status"], "promoted")
        self.assertAlmostEqual(ps.active("evoc_priors")["score"], 0.8)
        store.close()

    def test_hold_on_fail(self):
        store = Store(":memory:")
        self._seed(store)
        ps = PolicyStore(store)
        ps.put("evoc_priors", {"score": 0.5}, "active")
        ps.put("evoc_priors", {"score": 0.3}, "candidate")

        out = EvalRunner(store, runner).run_once()
        self.assertEqual(out["status"], "held")
        self.assertAlmostEqual(ps.active("evoc_priors")["score"], 0.5)
        store.close()

    def test_no_tasks_or_candidate(self):
        store = Store(":memory:")
        self.assertEqual(EvalRunner(store, runner).run_once()["status"],
                         "no_tasks")
        store.add_eval_task("t1", "task one")
        self.assertEqual(EvalRunner(store, runner).run_once()["status"],
                         "no_candidate")
        store.close()

    def test_seed_real_regression_tasks(self):
        store = Store(":memory:")
        self.assertEqual(seed_tasks(store), 3)
        ids = {t["id"] for t in store.eval_tasks()}
        self.assertIn("real-fence-wall", ids)
        self.assertIn("real-finance-saving", ids)
        self.assertIn("real-opportunity-cost", ids)
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
