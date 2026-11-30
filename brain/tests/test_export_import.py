# -*- coding: utf-8 -*-
"""CSV 导出/导入测试。"""
import csv
import os
import tempfile
import unittest

from brain.export_drafts import export_csv
from brain.import_drafts import import_csv
from brain.store import Store


class TestExportImport(unittest.TestCase):
    def test_roundtrip(self):
        store = Store(":memory:")
        store.add_fact("回测必须扣除手续费与滑点，否则收益虚高",
                       meta={"quote": "q", "status": "draft"})
        store.add_rule("最大回撤超过百分之十必须停止交易",
                       meta={"quote": "q2", "status": "draft"})

        fd, path = tempfile.mkstemp(suffix=".csv")
        os.close(fd)
        try:
            self.assertEqual(export_csv(store, path), 2)
            with open(path, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 2)

            rows[0]["status"] = "approved"
            rows[1]["status"] = "rejected"
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=rows[0].keys())
                w.writeheader()
                w.writerows(rows)

            counts = import_csv(store, path)
            self.assertEqual(counts["approved"], 1)
            self.assertEqual(counts["rejected"], 1)
            self.assertEqual(store.drafts(), [])
        finally:
            os.remove(path)
            store.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
