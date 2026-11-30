# -*- coding: utf-8 -*-
"""owner × scope 准入与摄取路由测试。"""
import json
import unittest

from brain.dualstore import KnowledgeStore
from brain.ingest import Ingestor
from brain.metacognition import MetaCognition
from brain.store import Store
from constraint_extractor import Constraint, ConstraintPipeline


class ScopeLLM:
    def complete(self, prompt):
        return json.dumps([
            {"text": "月收入 1 万", "kind": "fact", "scope": "environment",
             "quote": "月入1万", "confidence": 0.9},
            {"text": "机会成本是放弃的最高价值选项", "kind": "fact",
             "scope": "universal", "quote": "机会成本", "confidence": 0.9},
            {"text": "当地税率 20%", "kind": "rule", "scope": "rule",
             "quote": "税率20%", "confidence": 0.8},
        ], ensure_ascii=False)


class TestScopePolicy(unittest.TestCase):
    def test_only_environment_or_rule_askable(self):
        universal = Constraint("矩形是否包括正方形？", 0.8, 0.8, 0.9,
                               scope="universal", owner="ai")
        env = Constraint("一边靠墙还是四面围？", 0.9, 0.8, 0.9,
                         scope="environment", owner="user")
        shown = ConstraintPipeline.select_for_ask([universal, env])
        self.assertEqual([c.text for c in shown], [env.text])
        self.assertEqual(ConstraintPipeline.ask_prompt([universal]), "")

    def test_parameter_ask_format(self):
        c = Constraint("月收入（元）", 0.9, 0.9, 0.9,
                       scope="environment", owner="user",
                       kind="parameter")
        prompt = ConstraintPipeline.ask_prompt([c])
        self.assertIn("请填写", prompt)
        self.assertNotIn("请确认", prompt)

    def test_style_never_asked(self):
        style = Constraint("解释深度应偏向哪种？", 0.8, 0.8, 0.9,
                           scope="environment", owner="user",
                           kind="preference")
        self.assertEqual(ConstraintPipeline.ask_prompt([style]), "")

    def test_high_impact_ambiguity_before_low_impact_parameter(self):
        wall = Constraint("四面围还是靠墙？", 0.9, 0.8, 0.9,
                          scope="environment", owner="user",
                          kind="ambiguity")
        integer = Constraint("边长必须为整数米？", 0.3, 0.8, 0.9,
                             scope="environment", owner="user",
                             kind="parameter")
        shown = ConstraintPipeline.select_for_ask([integer, wall])
        self.assertEqual(shown[0].text, wall.text)

    def test_ingestor_routes_environment_to_raw(self):
        store = Store(":memory:")
        knowledge = KnowledgeStore()
        ing = Ingestor(store, ScopeLLM(), meta=MetaCognition(store),
                       knowledge=knowledge)
        claims = ing.ingest("doc", "收入/机会成本/税率")
        self.assertEqual(len(claims), 2)
        self.assertEqual(ing.last_environment, 1)
        # universal + rule 进知识库；环境类只留痕
        self.assertEqual(len(knowledge), 2)
        self.assertEqual(len(store.all_raw_events()), 1)
        self.assertFalse(any("月收入" in d.text
                             for d in knowledge.documents()))
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
