# -*- coding: utf-8 -*-
"""结构化方案评估测试。"""
import unittest

from brain.assessment import assess_option
from brain.morals import MoralImpact
from brain.rules import Rule


class TestAssessment(unittest.TestCase):
    def test_legal_and_moral_are_separate(self):
        rule = Rule("r1", condition={"jurisdiction": "US"},
                    obligation="需要牌照", exception=["licensed"],
                    jurisdiction="US")
        moral = MoralImpact("争议", ["第三方"], ["合法"], ["不公平"],
                            legal_status="legal")
        a = assess_option(
            "方案A", [rule], {"jurisdiction": "US"},
            moral=moral, risks=["声誉风险"])
        self.assertEqual(a.legal_status, "restricted")
        self.assertEqual(a.moral["legal_status"], "legal")
        self.assertIn("change_jurisdiction",
                      {x["change"] for x in a.alternatives})
        self.assertIn("声誉风险", a.risks)

    def test_clear_when_rule_not_applicable(self):
        rule = Rule("r1", condition={"jurisdiction": "US"})
        a = assess_option("方案B", [rule], {"jurisdiction": "CN"})
        self.assertEqual(a.legal_status, "clear")


if __name__ == "__main__":
    unittest.main(verbosity=2)
