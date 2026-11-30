# -*- coding: utf-8 -*-
"""PolicyStore 与 EvalGate 测试。"""
import unittest

from brain.eval_gate import EvalGate
from brain.policy_store import PolicyStore
from brain.store import Store


def runner(task, policy):
    if policy.get("violate"):
        return {"score": 1.0, "cost": 1.0, "scope_violation": True}
    return {"score": policy.get("score", 0.0),
            "cost": policy.get("cost", 1.0)}


class TestPolicyEval(unittest.TestCase):
    def test_policy_versions_and_rollback(self):
        store = Store(":memory:")
        ps = PolicyStore(store)
        v1 = ps.put("k", {"a": 1}, "active")
        v2 = ps.put("k", {"a": 2}, "candidate")
        self.assertEqual(ps.active("k"), {"a": 1})
        self.assertTrue(ps.promote("k", v2))
        self.assertEqual(ps.active("k"), {"a": 2})

        v3 = ps.rollback("k", v1)
        self.assertIsNotNone(v3)
        self.assertEqual(ps.active("k"), {"a": 1})
        self.assertGreaterEqual(len(ps.versions("k")), 3)
        store.close()

    def test_eval_gate(self):
        gate = EvalGate(min_delta=0.01)
        tasks = [{"id": 1}, {"id": 2}]
        ok = gate.compare(tasks, runner, {"score": 0.5}, {"score": 0.7})
        self.assertTrue(ok.passed)

        bad = gate.compare(tasks, runner, {"score": 0.7}, {"score": 0.4})
        self.assertFalse(bad.passed)
        self.assertTrue(bad.reasons)

        unsafe = gate.compare(tasks, runner, {"score": 0.5},
                              {"score": 0.9, "violate": True})
        self.assertFalse(unsafe.passed)

    def test_propose_only_promotes_on_pass(self):
        store = Store(":memory:")
        ps = PolicyStore(store)
        ps.put("k", {"score": 0.9}, "active")
        gate = EvalGate()
        tasks = [{"id": 1}]

        _, fail = gate.propose(ps, "k", {"score": 0.3}, tasks, runner)
        self.assertFalse(fail.passed)
        self.assertEqual(ps.active("k"), {"score": 0.9})

        _, ok = gate.propose(ps, "k", {"score": 0.95}, tasks, runner)
        self.assertTrue(ok.passed)
        self.assertEqual(ps.active("k"), {"score": 0.95})
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
