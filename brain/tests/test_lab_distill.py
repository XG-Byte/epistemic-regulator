# -*- coding: utf-8 -*-
"""靶场复盘 → 可迁移知识测试。"""
import json
import unittest

from brain.lab import LabRecorder
from brain.lab_distill import LabDistiller, is_unsafe
from brain.store import Store


class FakeLLM:
    def complete(self, prompt):
        return json.dumps([
            {"text": "错误信息可暴露版本", "kind": "detection_signal",
             "quote": "错误信息暴露版本号", "confidence": 0.8},
            {"text": "在 198.51.100.7 获取 flag{test}", "kind": "technique",
             "quote": "错误信息暴露版本号", "confidence": 0.9},
            {"text": "没有引用", "kind": "technique", "quote": "",
             "confidence": 0.5},
            {"text": "引用不存在", "kind": "technique",
             "quote": "不存在的原文", "confidence": 0.5},
        ], ensure_ascii=False)


class TestLabDistill(unittest.TestCase):
    def test_distill_filters(self):
        store = Store(":memory:")
        rec = LabRecorder(store)
        eid = rec.start("htb", "web", "app.lab.local")
        rec.action(eid, "passive", "app.lab.local",
                   meta={"note": "错误信息暴露版本号"})
        rec.finish(eid, outcome=1.0, success=True)

        distiller = LabDistiller(store, FakeLLM())
        claims = distiller.distill(eid)
        self.assertEqual(len(claims), 1)
        self.assertEqual(distiller.last_stats["no_quote"], 1)
        self.assertEqual(distiller.last_stats["quote_not_found"], 1)
        self.assertEqual(distiller.last_stats["unsafe"], 1)
        self.assertEqual(len(store.all_facts()), 1)
        self.assertEqual(store.all_facts()[0]["source"], "lab:" + eid)
        store.close()

    def test_is_unsafe(self):
        self.assertTrue(is_unsafe("flag{abc}", ""))
        self.assertTrue(is_unsafe("198.51.100.7", ""))
        self.assertFalse(is_unsafe("错误信息可暴露版本", ""))


if __name__ == "__main__":
    unittest.main(verbosity=2)

