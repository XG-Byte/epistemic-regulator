# -*- coding: utf-8 -*-
"""道德披露测试：只呈现，不裁决。"""
import unittest

from brain.morals import MoralAnalyzer


class TestMorals(unittest.TestCase):
    def test_disclosure_has_both_sides(self):
        a = MoralAnalyzer()
        impact = a.disclose(
            "某合法但高争议的安排", ["对方", "家庭"],
            ["法律允许", "个人选择"], ["可能被利用", "关系不对等"],
            intensity="high", social_norm="争议", legal_status="legal")
        text = a.render(impact)
        self.assertIn("法律允许", text)
        self.assertIn("可能被利用", text)
        self.assertIn("法律状态：legal", text)
        self.assertEqual(impact.to_dict()["intensity"], "high")


if __name__ == "__main__":
    unittest.main(verbosity=2)
