# -*- coding: utf-8 -*-
"""元认知持久化、拦截与 Prompt 注入测试。"""
import csv
import json
import os
import tempfile
import unittest

from brain.import_drafts import import_csv
from brain.llm import DeepSeekLLM
from brain.metacognition import MetaCognition, MetaRule
from brain.store import Store


class TestMetaStore(unittest.TestCase):
    def test_seed_versions_promote_archive_rollback(self):
        store = Store(":memory:")
        meta = MetaCognition(store)
        self.assertTrue(meta.axioms())
        self.assertEqual(len(store.active_meta_rules()), len(meta.rules))

        rule = MetaRule("x", "测试规则", "rule", scope=["a", "b"],
                        evidence=["e1", "e2"], check="assert x")
        meta.rules.append(rule)
        meta._persist(rule, "active")
        self.assertEqual(len(store.meta_versions("x")), 1)

        level, _ = meta.promote(rule)
        self.assertEqual(level, "invariant")
        self.assertEqual(len(store.meta_versions("x")), 2)

        self.assertTrue(meta.archive("x", "被证伪"))
        self.assertFalse(any(r.id == "x" and r.status == "active"
                             for r in meta.rules))
        self.assertEqual(len(store.meta_versions("x")), 3)

        self.assertTrue(meta.rollback("x", 1))
        self.assertTrue(any(r.id == "x" and r.status == "active"
                            for r in meta.rules))
        self.assertTrue(any(r["id"] == "x"
                            for r in store.active_meta_rules()))
        store.close()

    def test_meta_fields_roundtrip(self):
        store = Store(":memory:")
        meta = MetaCognition(store)
        rule = MetaRule("y", "可晋升规则", "rule",
                        scope=["a", "b"], evidence=["e1", "e2"],
                        check="assert y")
        meta.rules.append(rule)
        meta._persist(rule, "active")

        reloaded = MetaCognition(store).get("y")
        self.assertEqual(reloaded.check, "assert y")
        self.assertEqual(reloaded.scope, ["a", "b"])
        self.assertEqual(reloaded.evidence, ["e1", "e2"])
        level, _ = MetaCognition(store).promote("y")
        self.assertEqual(level, "invariant")
        store.close()

    def test_import_blocks_missing_quote(self):
        store = Store(":memory:")
        item_id = store.add_fact("没有来源的假事实", source="",
                                 meta={"quote": "", "status": "draft"})
        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.writer(f)
                w.writerow(["id", "table", "status"])
                w.writerow([item_id, "facts", "approved"])
            counts = import_csv(store, path)
            self.assertEqual(counts["blocked"], 1)
            self.assertEqual(store.drafts(), [])
            stored = store.get_item("facts", item_id)
            self.assertEqual(json.loads(stored["meta"])["status"], "rejected")
        finally:
            os.remove(path)
            store.close()

    def test_system_prompt_and_messages(self):
        meta = MetaCognition()
        prompt = meta.system_prompt()
        self.assertIn("【系统公理】", prompt)
        self.assertIn("自洽", prompt)
        self.assertIn("【系统不变量】", prompt)

        llm = DeepSeekLLM(api_key="sk-not-a-real-key", meta=meta)
        messages = llm._messages("hello")
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("自洽", messages[0]["content"])
        self.assertEqual(messages[-1]["role"], "user")


if __name__ == "__main__":
    unittest.main(verbosity=2)

