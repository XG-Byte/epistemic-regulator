# -*- coding: utf-8 -*-
"""靶场动作统计 → EVOC 先验测试。"""
import os
import tempfile
import unittest

from brain.core import ExternalBrain
from brain.lab import LabRecorder
from brain.lab_policy import (collect, compute_priors, load_priors,
                              promote_priors, save_priors)
from brain.scope_gate import ScopeGate
from brain.store import Store
from evoc_engine import Action, Environment, EVOCEngine


class Solver:
    def sample(self, k):
        return [0.5] * k


class TestLabPolicy(unittest.TestCase):
    def test_stats_and_priors(self):
        store = Store(":memory:")
        gate = ScopeGate()
        gate.allow("*.lab.local")
        rec = LabRecorder(store, gate)

        e1 = rec.start("htb", "web", "app.lab.local")
        rec.action(e1, "passive", "app.lab.local",
                   success=True, info_gain=0.2, cost=1.0)
        rec.action(e1, "active", "app.lab.local", success=True,
                   info_gain=0.5, cost=2.0, active=True,
                   human_approved=True)
        e2 = rec.start("htb", "web2", "app.lab.local")
        rec.action(e2, "passive", "app.lab.local",
                   success=False, info_gain=0.0, cost=1.0)

        stats = collect(store)
        self.assertEqual(stats["passive"]["count"], 2)
        self.assertAlmostEqual(stats["passive"]["success_rate"], 0.5)

        priors = compute_priors(stats)
        self.assertGreater(priors["tool"], priors["retrieve"])
        self.assertGreater(priors["retrieve"], 0)

        save_priors(store, priors)
        self.assertEqual(load_priors(store), {})
        self.assertTrue(promote_priors(store))
        self.assertEqual(load_priors(store), priors)
        store.close()

    def test_evoc_prior_changes_value(self):
        plain = EVOCEngine(Environment(action_priors={}), Solver())
        boosted = EVOCEngine(Environment(action_priors={"tool": 0.2}),
                             Solver())
        self.assertAlmostEqual(
            boosted.evoc(Action("tool")) - plain.evoc(Action("tool")), 0.2)

    def test_brain_loads_priors(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            store = Store(path)
            store.set_policy("evoc_priors", {"tool": 0.15})
            store.close()
            brain = ExternalBrain(path)
            self.assertAlmostEqual(
                brain.env.action_priors["tool"], 0.15)
            brain.close()
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main(verbosity=2)
