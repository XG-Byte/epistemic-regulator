# -*- coding: utf-8 -*-
"""通用机制生成器测试。"""
import json
import unittest

from brain.mechanism_generator import MechanismGenerator


class FakeLLM:
    def complete(self, prompt):
        return json.dumps([
            {"id": "a", "family": "labor", "name": "接单",
             "mechanism": "技能换钱", "legal": "legal",
             "capital_required": "0", "time_per_week": "20h",
             "skills": "剪辑", "gross_return": "按单",
             "ruin_risk": "low", "execution_steps": ["找客户", "交付"],
             "cost_break_even": "覆盖生活开支", "kill_criteria": "无单"},
            {"id": "b", "family": "trading", "name": "杠杆交易",
             "mechanism": "承担波动", "legal": "needs_license",
             "ruin_risk": "high", "execution_steps": ["仓位", "止损"],
             "cost_break_even": "高", "kill_criteria": "爆仓"},
        ], ensure_ascii=False)


class TestMechanismGenerator(unittest.TestCase):
    def test_templates_are_generic_families(self):
        options = MechanismGenerator().generate("1000元两个月做到10000元")
        self.assertGreaterEqual(len(options), 7)
        families = {o.family for o in options}
        self.assertIn("labor", families)
        self.assertIn("trading", families)

    def test_llm_options_parsed(self):
        options = MechanismGenerator(FakeLLM()).generate("目标")
        self.assertEqual(len(options), 2)
        self.assertEqual(options[0].name, "接单")
        self.assertEqual(options[0].execution_steps, ["找客户", "交付"])
        self.assertEqual(options[1].ruin_risk, "high")

    def test_bad_llm_falls_back_to_templates(self):
        class Bad:
            def complete(self, prompt):
                return "not json"
        options = MechanismGenerator(Bad()).generate("目标")
        self.assertGreaterEqual(len(options), 7)


if __name__ == "__main__":
    unittest.main(verbosity=2)
