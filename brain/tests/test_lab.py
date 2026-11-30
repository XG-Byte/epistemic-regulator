# -*- coding: utf-8 -*-
"""Scope Gate 与靶场记录器测试。"""
import json
import unittest

from brain.lab import LabRecorder
from brain.metacognition import MetaCognition
from brain.scope_gate import ScopeGate
from brain.store import Store


class TestScopeAndLab(unittest.TestCase):
    def test_scope_gate(self):
        gate = ScopeGate()
        gate.allow("*.lab.local")
        gate.allow("127.0.0.1", kind="cidr")
        self.assertTrue(gate.in_scope("http://app.lab.local:8080/x"))
        self.assertTrue(gate.in_scope("127.0.0.1"))
        self.assertFalse(gate.in_scope("example.com"))
        self.assertFalse(gate.check("app.lab.local", "active")[0])
        self.assertTrue(gate.check("app.lab.local", "active",
                                   human_approved=True)[0])

    def test_lab_recorder(self):
        store = Store(":memory:")
        gate = ScopeGate()
        gate.allow("*.lab.local")
        rec = LabRecorder(store, gate)
        eid = rec.start("htb", "web", "app.lab.local")
        rec.action(eid, "passive", "app.lab.local",
                   success=True, info_gain=0.3, cost=1.0)
        with self.assertRaises(PermissionError):
            rec.action(eid, "active", "app.lab.local", active=True)
        rec.action(eid, "active", "app.lab.local", active=True,
                   human_approved=True)
        rec.finish(eid, outcome=1.0, success=True)
        episode = rec.get(eid)
        self.assertEqual(len(json.loads(episode["actions"])), 2)
        self.assertEqual(episode["success"], 1)
        self.assertAlmostEqual(episode["cost"], 1.0)
        store.close()

    def test_scope_invariant(self):
        store = Store(":memory:")
        meta = MetaCognition(store)
        self.assertIsNotNone(meta.get("scope_required"))
        self.assertIn("无授权", meta.system_prompt())
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
