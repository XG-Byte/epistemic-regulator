# -*- coding: utf-8 -*-
"""元认知层测试。"""
import unittest

from brain.metacognition import MetaCognition, MetaRule


class TestMetaCognition(unittest.TestCase):
    def test_approval_requires_provenance(self):
        m = MetaCognition()
        self.assertFalse(m.check_approval({"text": "x"})[0])
        self.assertTrue(m.check_approval(
            {"source": "s", "quote": "q"})[0])
        self.assertFalse(m.check_approval(
            {"source": "s", "quote": "q", "stakes": "high"})[0])

    def test_promotion_gate(self):
        m = MetaCognition()
        r = MetaRule("r", "stmt", "rule", scope=["a"], evidence=["e1"])
        ok, reasons = m.promotion_eligible(r)
        self.assertFalse(ok)
        self.assertTrue(reasons)

        r.check = "assert x"
        r.scope = ["a", "b"]
        r.evidence = ["e1", "e2"]
        ok, _ = m.promotion_eligible(r)
        self.assertTrue(ok)

        level, _ = m.promote(r)
        self.assertEqual(level, "invariant")
        level, msg = m.promote(r)
        self.assertEqual(level, "invariant")
        self.assertIn("人类", msg)
        level, _ = m.promote(r, human=True)
        self.assertEqual(level, "axiom")

    def test_demote(self):
        m = MetaCognition()
        r = MetaRule("r", "stmt", "invariant")
        self.assertEqual(m.demote(r), "rule")
        self.assertEqual(r.status, "candidate")


if __name__ == "__main__":
    unittest.main(verbosity=2)
