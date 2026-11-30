# -*- coding: utf-8 -*-
"""规则适用性与合法替代测试。"""
import unittest

from brain.rules import Rule, RuleEngine


class TestRules(unittest.TestCase):
    def setUp(self):
        self.engine = RuleEngine()
        self.rule = Rule(
            "r1", condition={"jurisdiction": "US", "activity": "gambling"},
            obligation="需要州牌照", exception=["licensed"],
            jurisdiction="US", version="2026", as_of="2026-01-01",
            penalty="罚款/停业")

    def test_applies_and_exception(self):
        ctx = {"jurisdiction": "US", "activity": "gambling"}
        self.assertEqual(self.engine.applies(self.rule, ctx), "yes")
        ctx["flags"] = ["licensed"]
        self.assertEqual(self.engine.applies(self.rule, ctx), "no")

    def test_ambiguous_and_no(self):
        self.assertEqual(
            self.engine.applies(self.rule, {"activity": "gambling"}),
            "ambiguous")
        self.assertEqual(
            self.engine.applies(
                self.rule, {"jurisdiction": "CN", "activity": "gambling"}),
            "no")

    def test_legal_alternatives(self):
        a = self.engine.assess(
            self.rule, {"jurisdiction": "US", "activity": "gambling"})
        self.assertEqual(a.applies, "yes")
        changes = {x.change for x in a.alternatives}
        self.assertIn("change_jurisdiction", changes)
        self.assertIn("change_activity", changes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
