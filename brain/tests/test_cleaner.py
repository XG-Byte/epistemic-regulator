# -*- coding: utf-8 -*-
"""draft 清洗测试。"""
import unittest

from brain.dedup_and_filter import DedupFilter, is_generic
from brain.store import Store


def draft(text, conf=0.8):
    return {"quote": "q", "status": "draft", "confidence": conf}


class TestCleaner(unittest.TestCase):
    def test_generic(self):
        self.assertTrue(is_generic("该内容属于一种相关的方法和情况"))
        self.assertFalse(is_generic("回测必须扣除手续费与滑点，否则收益虚高"))

    def test_clean(self):
        store = Store(":memory:")
        store.add_fact("短定义", meta=draft("短定义"))
        store.add_fact("该内容属于一种相关的方法和情况",
                       meta=draft("该内容属于一种相关的方法和情况"))
        store.add_fact("回测必须扣除手续费与滑点，否则收益虚高",
                       confidence=0.7,
                       meta=draft("回测必须扣除手续费与滑点，否则收益虚高", 0.7))
        store.add_fact("回测必须扣除手续费与滑点，否则收益虚高。",
                       confidence=0.9,
                       meta=draft("回测必须扣除手续费与滑点，否则收益虚高。", 0.9))
        store.add_fact("EVOC 目标函数包含 λ_c 与 λ_h",
                       meta=draft("EVOC 目标函数包含 λ_c 与 λ_h"))

        stats = DedupFilter(store).run()
        self.assertEqual(stats["short"], 1)
        self.assertEqual(stats["generic"], 1)
        self.assertEqual(stats["duplicate"], 1)
        self.assertEqual(stats["remaining"], 2)
        remaining = [d["text"] for d in store.drafts()]
        self.assertTrue(any("否则收益虚高。" in t for t in remaining))
        self.assertTrue(any("EVOC" in t for t in remaining))
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
