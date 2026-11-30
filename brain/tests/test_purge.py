# -*- coding: utf-8 -*-
"""按来源清除测试。"""
import unittest

from brain.purge_sources import purge
from brain.store import Store


class TestPurge(unittest.TestCase):
    def test_purge_by_source(self):
        store = Store(":memory:")
        store.add_fact("旧项目条目", source="OLD.md#part-1",
                       meta={"status": "draft"})
        store.add_fact("保留条目", source="KEEP.md#part-1",
                       meta={"status": "draft"})
        stats = purge(store, ["OLD.md"])
        self.assertEqual(stats["OLD.md"], 1)
        facts = store.all_facts()
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["text"], "保留条目")
        store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
