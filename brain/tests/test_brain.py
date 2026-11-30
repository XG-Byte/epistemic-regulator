# -*- coding: utf-8 -*-
"""外置大脑骨架测试。"""
import json
import os
import tempfile
import unittest

from brain.core import ExternalBrain
from brain.store import Store
from constraint_extractor import ConstraintExtractor
from evoc_engine import Environment


FENCE = "用20米篱笆围一块矩形菜地，最大面积是多少？"


class ChoiceLLM:
    def complete(self, prompt):
        if "已有约束" in prompt:
            return "[]"
        return json.dumps([{
            "text": "是否允许靠墙？",
            "choice": {
                "question": "是否允许靠墙？",
                "options": ["四面围", "一边靠墙"],
            },
            "impact": 0.8, "uncertainty": 0.8, "resolvable": 0.9,
            "cluster": "wall", "is_root": True,
        }], ensure_ascii=False)


class FakeMemory:
    def search(self, query, k=5):
        return [{"kind": "fact", "text": "fake evidence", "score": 1.0}]

    def remember_episode(self, task, summary, outcome=0.0, meta=None):
        return "e1"

    def remember_fact(self, text, **kwargs):
        return "f1"

    def remember_rule(self, text, **kwargs):
        return "r1"


class TestStore(unittest.TestCase):
    def test_persist(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            s = Store(path)
            s.add_fact("用户偏好：答案要注明假设", confidence=0.8)
            s.close()

            s2 = Store(path)
            facts = s2.all_facts()
            s2.close()
            self.assertEqual(len(facts), 1)
            self.assertIn("注明假设", facts[0]["text"])
        finally:
            os.unlink(path)


class TestMemory(unittest.TestCase):
    def test_search(self):
        b = ExternalBrain()
        b.remember_fact("篱笆题默认四面围")
        b.remember_fact("股票行情与成交量")
        hits = b.memory.search("篱笆围菜地", k=2)
        b.close()
        self.assertTrue(hits)
        self.assertIn("篱笆", hits[0]["text"])

    def test_cross_session(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            b1 = ExternalBrain(db_path=path)
            b1.remember_fact("用户偏好：答案要注明假设")
            b1.close()

            b2 = ExternalBrain(db_path=path)
            hits = b2.memory.search("用户偏好", k=3)
            b2.close()
            self.assertTrue(any("注明假设" in h["text"] for h in hits))
        finally:
            os.unlink(path)


class TestKnowledge(unittest.TestCase):
    def test_rules(self):
        b = ExternalBrain()
        b.remember_rule("围菜地默认四面")
        cons = b.kb.constraints_for("菜地最大面积")
        b.close()
        self.assertTrue(any("四面" in c for c in cons))


class TestThink(unittest.TestCase):
    def test_ask(self):
        b = ExternalBrain(env=Environment(max_asks=1, lambda_h=0.1,
                                          max_samples=2))
        out = b.think(FENCE)
        b.close()
        self.assertEqual(out.kind, "ask")
        self.assertTrue(any("四面" in r for r in out.roots))

    def test_choices(self):
        b = ExternalBrain(
            env=Environment(max_asks=1, lambda_h=0.1, max_samples=2),
            extractor=ConstraintExtractor(llm=ChoiceLLM()),
        )
        out = b.think(FENCE)
        b.close()
        self.assertEqual(out.kind, "ask")
        self.assertEqual(out.choices[0]["options"], ["四面围", "一边靠墙"])

    def test_swap_memory(self):
        b = ExternalBrain(
            env=Environment(max_asks=1, lambda_h=0.1, max_samples=2),
            memory=FakeMemory(),
        )
        out = b.think(FENCE)
        b.close()
        self.assertIn("fake evidence", out.evidence)

    def test_metacognition_injected(self):
        b = ExternalBrain()
        try:
            self.assertIsNotNone(b.meta.get("provenance"))
        finally:
            b.close()

    def test_answer(self):
        b = ExternalBrain(env=Environment(max_asks=1, lambda_h=0.9,
                                          max_samples=2))
        out = b.think(FENCE)
        b.close()
        self.assertEqual(out.kind, "answer")
        self.assertTrue(out.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
