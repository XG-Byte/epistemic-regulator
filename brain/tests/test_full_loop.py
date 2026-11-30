# -*- coding: utf-8 -*-
"""完整闭环：任务 → 检索 → 实例化 → 输出 → 反馈 → 入库 → 再跑。"""
import json
import re
import unittest

from brain.answer_pipeline import AnswerPipeline
from brain.core import ExternalBrain
from brain.distiller import FeedbackDistiller
from brain.instantiator import OptionInstantiator


class FakeLLM:
    def complete(self, prompt, **kwargs):
        if "把用户反馈提炼" in prompt:
            return json.dumps({
                "text": "SQL 注入审计：字符串拼接必须改为参数化查询",
                "kind": "rule", "scope": "task", "confidence": 0.9,
            }, ensure_ascii=False)
        if "机制实例化器" in prompt:
            m = re.search(r"\[([^\]]+)\]", prompt)
            kid = m.group(1) if m else "hypothesis"
            return json.dumps([{
                "id": "o1", "name": "参数化查询修复",
                "mechanism": "用占位符绑定外部输入",
                "evidence": kid,
                "execution_steps": ["改 execute", "补注入测试"],
            }], ensure_ascii=False)
        return "[]"


class TestFullLoop(unittest.TestCase):
    def test_learn_then_retrieve(self):
        llm = FakeLLM()
        brain = ExternalBrain(":memory:")
        brain.instantiator = OptionInstantiator(llm)
        brain.distiller = FeedbackDistiller(brain.memory, llm)
        pipe = AnswerPipeline(brain)

        first = pipe.run("审计 SQL 注入")
        self.assertEqual(first.kind, "answer")
        self.assertEqual(len(first.options), 7)
        self.assertEqual(first.options[0]["source"], "template_fallback")

        rep = pipe.learn("审计 SQL 注入", first.text,
                         "字符串拼接必须改为参数化查询",
                         kind="correction")
        self.assertTrue(rep.accepted)
        hits = brain.memory.search("SQL 注入")
        self.assertTrue(any("参数化查询" in h["text"] for h in hits))

        second = pipe.run("审计 SQL 注入")
        self.assertEqual(len(second.options), 1)
        self.assertEqual(second.options[0]["source"], "retrieved")
        self.assertTrue(second.options[0]["evidence"])
        brain.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
